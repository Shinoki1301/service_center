"""Яндекс Диск. Приложению достаточно доступа к собственной папке."""
import hashlib
import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from app.services.backup import KEEP, PATTERN, log

API = "https://cloud-api.yandex.net/v1/disk/resources"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, method="GET", token=None, data=None):
    if urlsplit(url).scheme != "https":
        raise RuntimeError("Разрешены только HTTPS-ссылки.")
    headers = {"Accept":"application/json"}
    if token:
        headers["Authorization"] = "OAuth " + token
    if data is not None:
        headers["Content-Type"] = "application/octet-stream"
    req = Request(url, method=method, headers=headers, data=data)
    try:
        with build_opener(NoRedirect).open(req, timeout=90) as response:
            body = response.read()
            return json.loads(body) if body and method == "GET" else {}
    except HTTPError as error:
        raise RuntimeError(f"Яндекс Диск HTTP {error.code}. Проверьте токен, доступ и свободное место.") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Яндекс Диск недоступен. Проверьте сеть и HTTPS.") from None


def upload(path, token):
    remote = "app:/" + path.name
    link = request(API+"/upload?"+urlencode({"path":remote,"overwrite":"false"}),token=token)
    data = path.read_bytes()
    # На одноразовый адрес загрузки токен не отправляется.
    request(link["href"],"PUT",data=data)
    for attempt in range(5):
        info = request(API+"?"+urlencode({"path":remote}),token=token)
        if info.get("sha256"):
            break
        time.sleep(2)
    if info.get("size") != len(data) or info.get("sha256","").lower() != hashlib.sha256(data).hexdigest():
        raise RuntimeError("Размер или SHA-256 копии на Диске не подтверждён.")
    names = []
    offset = 0
    while True:
        params = urlencode({"path":"app:/","limit":100, "offset":offset})
        listing = request(API+"?"+params,token=token)["_embedded"]
        items = listing["items"]
        names.extend(x["name"] for x in items if x["type"]=="file" and PATTERN.fullmatch(x["name"]))
        offset += len(items)
        if not items or offset >= listing["total"]:
            break
    if path.name not in names:
        raise RuntimeError("Копия пока не появилась в списке файлов на Диске.")
    for name in sorted(names,reverse=True)[KEEP:]:
        params = urlencode({"path":"app:/"+name,"permanently":"false"})
        request(API+"?"+params,"DELETE",token)
        log("Ротация в облаке | отправлена в корзину " + name)
