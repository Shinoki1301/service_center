"""Запуск задания из терминала или планировщика Windows."""
import argparse
from app.services.backup import run


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local",action="store_true",help="Только локальная проверка")
    args = parser.parse_args()
    try:
        path = run(local=args.local)
        print("OK", path)
    except RuntimeError as error:
        raise SystemExit(str(error))
