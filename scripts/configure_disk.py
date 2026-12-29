"""Настройка доступа к отдельной папке приложения на Яндекс Диске."""
from getpass import getpass, GetPassWarning
import re
import warnings
import webbrowser

from app.services.backup import ROOT
from app.services.disk import API, request


def main():
    warnings.simplefilter("error", GetPassWarning)
    path = ROOT / ".env.backup"
    if path.exists():
        raise SystemExit("Файл .env.backup уже есть. Отменено без изменения файла.")
    client = input("ClientID приложения Яндекс OAuth: ").strip()
    if not re.fullmatch("[a-zA-Z0-9_-]{10,100}",client):
        raise SystemExit("Проверьте ClientID.")
    url = "https://oauth.yandex.ru/authorize?response_type=token&client_id=" + client
    print("Откройте ссылку, если браузер не запустился:",url)
    webbrowser.open(url)
    token = getpass("Вставьте полученный OAuth-токен (ввод скрыт): ").strip()
    if not token or not token.isascii() or any(char.isspace() for char in token):
        raise SystemExit("Нужен токен без пробелов.")
    request(API+"?path=app%3A%2F&limit=1",token=token)
    with path.open("x", encoding="utf-8") as file:
        file.write("YANDEX_TOKEN="+token+"\n")
    print("Доступ к папке приложения проверен. Токен сохранён локально в .env.backup.")


if __name__ == "__main__":
    try:
        main()
    except GetPassWarning:
        raise SystemExit("Откройте PowerShell для скрытого ввода.")
    except RuntimeError as error:
        raise SystemExit(str(error))
