# Orbis (11.12.2026): Солнце для «Планеты» кноба — снимки NASA SDO (AIA 171, золотая корона; Костя выбрал по картинкам).
# Подпись в описании изделия: «Courtesy of NASA/SDO and the AIA, EVE, and HMI science teams».
# Сервер сам: раз в 30 мин — свежий снимок (%LOCALAPPDATA%/orbis-server/cache/orbis_sun/latest.jpg); на каждый из последних DAYS дней — снимок ближе
# к полудню UTC из архива SDO (…/orbis_sun/ГГГГММДД.jpg; оборот Солнца — ~27 дней: машина времени колесом).
# Кадр — уже под кноб: диск с короной заполняет круг, 480×480 (середина — 466×466 окна), JPEG (ffmpeg; PIL в окружении нет).
# Отдаёт: /xiaozhi/ota/orbis/sun?d=N — N дней назад (0 — сейчас), заголовок X-Sun-Time — время снимка (UTC, с).
import asyncio
import calendar
import os
import re
import time

import aiohttp
from aiohttp import web

from config.logger import setup_logging

TAG = __name__
CH = "0171"
LATEST = f"https://sdo.gsfc.nasa.gov/assets/img/latest/latest_1024_{CH}.jpg"
BROWSE = "https://sdo.gsfc.nasa.gov/assets/img/browse/{y:04d}/{m:02d}/{d:02d}/"
# кэш — вне Dropbox (Dropbox держит свежие файлы и замена падала: WinError 32)
DIR = os.path.join(os.environ.get("LOCALAPPDATA", "data"), "orbis-server", "cache", "orbis_sun")
DAYS = 27
PERIOD = 30 * 60
VF = ("crop=iw*0.94:ih*0.94,scale=480:480:flags=lanczos,"                # диск с короной — на весь круг; 480 — кратно 16
      # (распаковщик JPEG кноба), кноб берёт середину 466×466
      "drawbox=x=0:y=ih-18:w=iw:h=18:color=black:t=fill")                # подпись SDO внизу — убрать


class OrbisSun:
    def __init__(self):
        self.logger = setup_logging()
        self.lock = asyncio.Lock()
        os.makedirs(DIR, exist_ok=True)

    async def _get(self, s, url):
        async with s.get(url) as r:
            if r.status != 200:
                raise RuntimeError(f"{url}: {r.status}")
            return await r.read()

    async def _make(self, jpg, dst, t):
        src = dst + ".src.jpg"
        open(src, "wb").write(jpg)
        p = await asyncio.create_subprocess_exec("ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", VF, "-q:v", "3",
                                                 dst + ".tmp.jpg", stderr=asyncio.subprocess.PIPE)
        _, err = await p.communicate()
        os.remove(src)
        if p.returncode != 0:
            raise RuntimeError(f"ffmpeg: {err.decode(errors='ignore')[:200]}")
        os.replace(dst + ".tmp.jpg", dst)
        os.utime(dst, (t, t))               # время файла = время снимка

    async def _day(self, s, day_t):
        """Снимок за сутки day_t (начало суток UTC) — ближе к полудню."""
        g = time.gmtime(day_t)
        dst = os.path.join(DIR, time.strftime("%Y%m%d", g) + ".jpg")
        if os.path.exists(dst):
            return
        html = (await self._get(s, BROWSE.format(y=g.tm_year, m=g.tm_mon, d=g.tm_mday))).decode(errors="ignore")
        names = sorted(set(re.findall(rf'(\d{{8}}_(\d{{6}})_1024_{CH}\.jpg)', html)))
        if not names:
            raise RuntimeError(f"в архиве за {time.strftime('%Y-%m-%d', g)} снимков нет")
        name, hms = min(names, key=lambda n: abs(int(n[1][:2]) * 60 + int(n[1][2:4]) - 720))
        url = BROWSE.format(y=g.tm_year, m=g.tm_mon, d=g.tm_mday) + name
        t = calendar.timegm(time.strptime(name[:15], "%Y%m%d_%H%M%S"))
        await self._make(await self._get(s, url), dst, t)

    async def refresh(self):
        async with self.lock, aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as s:
            await self._make(await self._get(s, LATEST), os.path.join(DIR, "latest.jpg"), int(time.time()))
            today = int(time.time()) // 86400 * 86400
            got = 0
            for k in range(1, DAYS):
                try:
                    before = os.path.exists(os.path.join(DIR, time.strftime("%Y%m%d", time.gmtime(today - k * 86400)) + ".jpg"))
                    await self._day(s, today - k * 86400)
                    got += 0 if before else 1
                except Exception as e:
                    self.logger.bind(tag=TAG).warning(f"Orbis: Солнце, архив: {e}")
            for f in os.listdir(DIR):           # старше DAYS дней — убрать
                m = re.match(r"(\d{8})\.jpg$", f)
                if m and calendar.timegm(time.strptime(m.group(1), "%Y%m%d")) < today - DAYS * 86400:
                    os.remove(os.path.join(DIR, f))
        self.logger.bind(tag=TAG).info(f"Orbis: Солнце обновлено (из архива докачано дней: {got})")

    async def run(self):
        while True:
            try:
                await self.refresh()
                await asyncio.sleep(PERIOD)
            except Exception as e:
                self.logger.bind(tag=TAG).error(f"Orbis: Солнце не обновилось: {e}")
                await asyncio.sleep(300)

    async def handle_get(self, request):
        try:
            d = max(0, min(DAYS - 1, int(request.query.get("d", "0"))))
        except ValueError:
            d = 0
        if d == 0:
            path = os.path.join(DIR, "latest.jpg")
        else:
            day = int(time.time()) // 86400 * 86400 - d * 86400
            path = os.path.join(DIR, time.strftime("%Y%m%d", time.gmtime(day)) + ".jpg")
        if not os.path.exists(path):
            return web.Response(status=404, text="no sun")
        data = open(path, "rb").read()
        return web.Response(body=data, content_type="image/jpeg", headers={"X-Sun-Time": str(int(os.path.getmtime(path)))})
