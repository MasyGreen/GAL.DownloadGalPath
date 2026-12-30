import json
import os
import datetime
import sys
import ssl
from ftplib import FTP_TLS
from shutil import copy2
import collections
import keyboard

from datetime import datetime, timezone
from ProjectClass.cl_printmsg import CLPrintMsg
from ProjectClass.cl_uncdate import CLUNCDate

try:
    from sets import Set
except ImportError:
    Set = set

class AppSettings:
    def __init__(self):
        # Каталог запуска
        self.current_folder:str = ''

        # Локальная папка для скачивания файлов с FTP
        self.folder_local_ftp:str = ''

        # Отладка (подмена на локальный каталог) Папка с пустыми файлами для отладки (отладка отбора файлов)
        self.debug_folder_process:str=''
        # Отладка (подмена на локальный каталог)
        self.IsDebug:bool = True

        # Debug - выводить отладочную информацию
        self.IsPrintDebug: bool = False
        # Debug - выводить отладочную информацию (уровень 0..2)
        self.PrintDebugLevel: int = 0

        self.host:str = 'ftp.galaktika.ru'
        self.user:str = ''
        self.password:str = ''

# Чтение настроек из файла
def read_settings(settings_file_name):
    app_settings = AppSettings()
    members = [attr for attr in dir(app_settings) if
               not callable(getattr(app_settings, attr)) and not attr.startswith("__")]

    # Create settings file
    if not os.path.exists(settings_file_name):
        printmsg.print_header(f'Create new {settings_file_name}...')

        default = {}

        # Default json value
        for member in members:
            default[member] = getattr(app_settings, member)

        # Write default value to json file
        with open(settings_file_name, "w", encoding="utf-8") as f:
            json.dump(default, f, ensure_ascii=False, indent=2)

        # Return default value
        return False, app_settings

    with open(settings_file_name, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    for member in members:
        setattr(app_settings, member, cfg.get(member, getattr(app_settings, member)))

    return True, app_settings

# Получаем список файлов на FTP или из локальной папки (отладка)
def get_ftp_list_file(app_settings:AppSettings):
    printmsg.print_header(f'F: СПИСОК ФАЙЛОВ ДЛЯ ОБРАБОТКИ')
    result = []
    if app_settings.IsDebug:
        for filename in os.listdir(app_settings.debug_folder_process):
            _row = {"file_path": f'{app_settings.debug_folder_process}', "file_name": filename.upper(), "ftp_dir": "local"}
            result.append(_row)
    else:
        try:
            # Считаем, что двух уровневая структура
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.maximum_version = ssl.TLSVersion.TLSv1_3
            ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
            enc = "utf-8"

            ftps = FTP_TLS(context=ctx)
            ftps.encoding = enc
            ftps.connect(app_settings.host, 21, timeout=15)

            try:
                ftps.login(app_settings.user, app_settings.password)
                ftps.prot_p()
                root_dirs = ftps.nlst()
                for root_dir in root_dirs:  # корневые каталоги
                    ftps.cwd(f'\\{root_dir}')  # переход в подкаталог
                    sub_dirs = ftps.nlst()  # список файлов в подкаталоге
                    for sub_dir in sub_dirs:
                        _row = {"file_path": f'{app_settings.host}\\{root_dir}\\{sub_dir}',
                                "file_name": sub_dir.upper(), "ftp_dir": root_dir}
                        # Для отладки ограничить длину len
                        result.append(_row)
                ftps.quit()
            except Exception as e:
                print(enc, "->", e)
                ftps.close()
        except Exception as e:
            printmsg.print_error(f'FTP: {app_settings.host=}, {app_settings.user=}, {app_settings.password=} {e}')

    return result

# Дополнение list_ftp_file индексом и номером версии
def parse_ftp_list_name(list_ftp_file):
    printmsg.print_header (f'F: РАЗБОР ИМЕНИ ФАЙЛОВ')
    for item in list_ftp_file:
        # ожидаемый формат имени [Z_ZARREP_RES_9.1.114.0.ZIP, Z_Report_9.1.172.0.zip, C_EXTFUN.ZIP]
        # удаляем из имени ['.ZIP', '_RES', '.'] [Z_ZARREP_911140, Z_Report_911720, Z_PFRep]
        # получаем приводимый к единому виду номер
        index_file_name = item.get('file_name')
        index_file_name = index_file_name.replace('.ZIP', '').replace('_RES_', '_').replace('#COMPTITLE', '').replace("'", '')

        new_name_version = {}
        index_file_version = 0
        # Если формат имени Z_ZARREP_911140 - значит есть история, получаем версию
        if index_file_name.find("_9") != -1:
            split_name = index_file_name.split('.')
            if len(split_name) > 1:
                new_name_version = split_name[0]
                for _el in split_name[1:]:
                    new_name_version += _el.zfill(3)
            try:
                index_file_version = int(new_name_version[new_name_version.find("_9") + 1:len(new_name_version)])
                index_file_name = index_file_name[:index_file_name.find("_9")]
            except Exception as e:
                printmsg.print_error(f'FTP ({item.get("file_name")}): {index_file_name=}, {index_file_name=}, {e}')

        # сохраняем версию для получения максимальной при копировании
        item["index_version"] = index_file_version
        item["index_name"] = index_file_name

def ftp_get_modify_datetime(ftp: FTP_TLS, filename: str) -> datetime:
    """
    Попытаться получить время изменения файла с FTP.
    Использует MDTM (возвращает время в UTC по RFC). Возвращает timezone-aware datetime (UTC).
    """
    resp = ftp.sendcmd(f"MDTM {filename}")
    # Ожидается ответ вида: "213 YYYYMMDDHHMMSS"
    if resp.startswith("213 "):
        timestr = resp[4:].strip()
        dt_utc = datetime.strptime(timestr, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        return dt_utc
    raise RuntimeError(f"Unexpected MDTM response: {resp}")

# Скачиваем файлов c FTP
def download_file_from_ftp(app_settings:AppSettings,remote_dir:str, remote_path:str, local_path:str):
    printmsg.print_header(f'F: СКАЧИВАНИЕ FTP')
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")

        enc = "utf-8"
        ftps = FTP_TLS(context=ctx)
        ftps.encoding = enc
        ftps.connect(app_settings.host, 21, timeout=15)
        try:
            ftps.login(app_settings.user, app_settings.password)
            ftps.prot_p()
            ftps.nlst()

            ftps.cwd(f'\\{remote_dir}')  # переход в подкаталог
            try:

                # получить время изменения на сервере (UTC)
                try:
                    dt_utc = ftp_get_modify_datetime(ftps, remote_path)
                except Exception as ex:
                    printmsg.print_error(f'Не удалось получить время с FTP: {ex}')
                    dt_utc = None

                # скачать файл корректно (закроет файловый дескриптор)
                with open(local_path, 'wb') as f:
                    ftps.retrbinary("RETR " + remote_path, f.write)

                ftps.quit()
                ftps.close()

                file_date = CLUNCDate.unc_to_moskow(dt_utc, printmsg)

                dt_epoch = file_date.timestamp()
                os.utime(local_path, (dt_epoch, dt_epoch))

            except Exception as e:
                printmsg.print_error(f"Connection Error\n{e}")

            ftps.quit()
        except Exception as e:
            print(enc, "->", e)
            ftps.close()




    except Exception as e:
        printmsg.print_error(f"Couldn't find server\n{e}")
    ftps.close()  # Close FTP connection
    ftp = None

# Запуск скачивания файлов по списку
def download_files(app_settings:AppSettings, download_list):
    printmsg.print_header(f'F: ЗАДАЧА НА СКАЧИВАНИЕ')
    num = 0
    if app_settings.IsDebug:
        for item in download_list:
            num = num + 1
            from_file: str = os.path.join(app_settings.debug_folder_process, item.get('file_name'))
            to_file: str = os.path.join(app_settings.folder_local_ftp, item.get('file_name'))
            try:
                copy2(from_file, to_file)  # копирование с сохранением атрибутов
                printmsg.print_debug(f"COPY: {from_file} -> {to_file}")
            except Exception as e:
                printmsg.print_error(f"Error: {from_file} -> {to_file}\n{e}")
    else:
        for item in download_list:
            num = num + 1
            printmsg.print_debug(f"File {num} in {len(download_list)}. Download from FTP: {item.get('file_path')} ,ftp={item.get('ftp_dir')}")
            download_file_from_ftp(app_settings, item.get('ftp_dir'), item.get('file_name'),f"{app_settings.folder_local_ftp}\\{item.get('file_name')}")


def main():
    printmsg.print_header('Create: Maxim Cherepanov masygreen@gmail.com (c), 05.2020-11.2025')

    # Settings file name
    settings_file_name = "config.json"

    # Read or create Settings
    is_exist, app_settings = read_settings(settings_file_name)

    if not is_exist:
        printmsg.print_success(f'Нажмите ПРОБЕЛ для выхода...')
        keyboard.wait("space")
        sys.exit()

    app_settings.current_folder = os.getcwd()
    app_settings.folder_local_ftp = os.path.join(os.getcwd(), 'Download')
    if app_settings.debug_folder_process == '':
        app_settings.debug_folder_process = os.path.join(os.getcwd(), 'TestFileList')

    # Установка отладки в журнале
    printmsg.set_debug(app_settings.IsPrintDebug)
    printmsg.set_debug_level(app_settings.PrintDebugLevel)
    printmsg.print_service_message(f'Вывод отладочной информации {app_settings.IsPrintDebug}/{app_settings.PrintDebugLevel}')

    # Создаем рабочий каталог FTP
    if not os.path.exists(app_settings.folder_local_ftp):
        os.makedirs(app_settings.folder_local_ftp)

    # 1. Получаем листинг файлов на FTP в массив ftp_file_list
    printmsg.print_header(f'STEP 1. Список файлов')

    # список файлов с FTP
    ftp_file_list = get_ftp_list_file(app_settings)

    for item in ftp_file_list:
        printmsg.print_debug(f'\t{item}')

    # 2. Дополняем ftp_file_list номером версии и именем группы
    printmsg.print_header(f'STEP 2. Унификация по имени и версии')
    parse_ftp_list_name(ftp_file_list)
    for item in ftp_file_list:
        printmsg.print_debug(f'\t{item}')

    download_list = []  # файлы для загрузки

    # 3. Группируем ftp_file_list составляя список для загрузки
    printmsg.print_header(f'STEP 3. Формирование списка загрузки')

    # Группировка
    grouped = collections.defaultdict(list)
    for item in ftp_file_list:
        grouped[item['index_name']].append(item)

    # Выбираем максимальные версии
    for item, group in grouped.items():
        # Отбор элемента с максимальной версией
        max_version = 0
        max_version_item = {}
        for it in group:
            cur_version = it.get('index_version')
            if cur_version >= max_version:
                max_version_item = it
                max_version = cur_version

        download_list.append(max_version_item)  # собираем максимальные версии

    for item in download_list:
        printmsg.print_debug(f'\t{item}')

    # 4. Скачиваем отсутствующие архивы
    printmsg.print_header(f'STEP 4. Загрузка')
    printmsg.print_header(f'Step 4.1 Удалить старые файлы')
    # удалить пересекающиеся файлы для загрузки, проще выкачать заново
    for filename in os.listdir(app_settings.folder_local_ftp):
        printmsg.print_debug(f'DEL: {os.path.join(app_settings.folder_local_ftp, filename)}')
        os.remove(os.path.join(app_settings.folder_local_ftp, filename).lower())

    printmsg.print_header(f'Step 4.2 Загрузка файлов')
    download_files(app_settings, download_list)

    # 5. Переименование (добавление даты в начало файла - чтоб при разархивации более новые затирали старые общие файлы)
    printmsg.print_header(f'STEP 5. Переименование')
    for filename in os.listdir(app_settings.folder_local_ftp):
        from_file: str = os.path.join(app_settings.folder_local_ftp, filename).lower()

        # Префикс дата модификации
        dt = os.path.getmtime(from_file)
        dtt1 = datetime.fromtimestamp(dt)
        dtt2 = dtt1.strftime('%Y%m%d')
        to_file: str = os.path.join(app_settings.folder_local_ftp, f"{dtt2}_{filename}")

        os.rename(from_file, to_file)
        printmsg.print_debug(f"RENAME: {from_file} -> {to_file}")

if __name__ == '__main__':
    printmsg = CLPrintMsg()
    main()
