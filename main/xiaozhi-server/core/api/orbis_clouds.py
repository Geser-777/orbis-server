# Orbis (11.12.2026): живые облака для окна «Планета» кноба. Источник — Live Cloud Maps (clouds.matteason.co.uk,
# CC0; данные EUMETSAT — в описании изделия: «Contains modified EUMETSAT data»), обновление раз в 3 часа.
# Отдаёт: 'ECL1', u16 512, u16 256, затем 512×256 байт облачности (0 — ясно, 255 — облако), равнопромежуточная проекция;
# с ?z=1 (11.12.2026, Костя: «чтобы быстро загружал») — 'ECL2', u16 512, u16 256, u32 длина, затем zlib от 512×256 байт
# по 16 ступеней (0..15; кноб умножает на 17) — ~30 КБ вместо 131.
# Сервер сам берёт свежую карту раз в час (run — из http_server), кноб получает готовую сразу (кэш %LOCALAPPDATA%/orbis-server/cache/orbis_clouds.bin);
# перевод PNG -> серое — ffmpeg (PIL в окружении нет).
import asyncio
import os
import struct
import time
import zlib

import aiohttp
import numpy as np
from aiohttp import web

from config.logger import setup_logging

TAG = __name__
URL = "https://clouds.matteason.co.uk/images/1024x512/clouds-alpha.png"
W, H = 512, 256
MAX_AGE = 3 * 3600
PERIOD = 3600               # сам — раз в час (источник обновляется раз в 3 часа, время выхода не угадываем)
_CDIR = os.path.join(os.environ.get("LOCALAPPDATA", "data"), "orbis-server", "cache")     # вне Dropbox
os.makedirs(_CDIR, exist_ok=True)
CACHE = os.path.join(_CDIR, "orbis_clouds.bin")
LO, HI, GAMMA = 150.0, 245.0, 1.3


class OrbisClouds:
    def __init__(self):
        self.logger = setup_logging()
        self.lock = asyncio.Lock()

    async def _refresh(self):
        png = CACHE + ".png"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as s:
            async with s.get(URL) as r:
                if r.status != 200:
                    raise RuntimeError(f"источник ответил {r.status}")
                open(png, "wb").write(await r.read())
        p = await asyncio.create_subprocess_exec(
            "ffmpeg", "-y", "-loglevel", "error", "-i", png, "-vf", f"alphaextract,scale={W}:{H}:flags=area",
            "-f", "rawvideo", "-pix_fmt", "gray", "-", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await p.communicate()
        os.remove(png)
        if p.returncode != 0 or len(out) != W * H:
            raise RuntimeError(f"ffmpeg: {err.decode(errors='ignore')[:200]} ({len(out)} байт)")
        # карта Live Cloud Maps «тяжёлая»: дымка над ясным океаном ~130, середина ~225 из 255 — Земля выходила бы вся
        # белой. Ниже LO — ясно, выше — плотнее, с подъёмом (тонкое — прозрачнее)
        a = np.frombuffer(out, np.uint8).astype(np.float32)
        a = np.clip((a - LO) / (HI - LO), 0, 1) ** GAMMA * 255
        out = a.astype(np.uint8).tobytes()
        tmp = CACHE + ".tmp"
        open(tmp, "wb").write(b"ECL1" + struct.pack("<HH", W, H) + out)
        os.replace(tmp, CACHE)
        self.logger.bind(tag=TAG).info(f"Orbis: облака обновлены, облачность {sum(out) / len(out) / 2.55:.0f} %")

    async def _refresh_safe(self):
        async with self.lock:
            try:
                await self._refresh()
                return True
            except Exception as e:
                self.logger.bind(tag=TAG).error(f"Orbis: облака не обновились: {e}")
                return False

    async def run(self):
        """Фоном: сразу при старте и потом раз в час — свежая карта в кэш."""
        while True:
            ok = await self._refresh_safe()
            await asyncio.sleep(PERIOD if ok else 300)

    async def handle_get(self, request):
        if not os.path.exists(CACHE):           # сервер только запустился и ещё не успел — один раз сейчас
            await self._refresh_safe()
        if not os.path.exists(CACHE):
            return web.Response(status=503, text="no clouds")
        data = open(CACHE, "rb").read()
        t = int(os.path.getmtime(CACHE))
        if request.query.get("z") == "1":
            q = bytes(v >> 4 for v in data[8:])
            z = zlib.compress(q, 9)
            data = data[:2] + b"L2" + data[4:8] + struct.pack("<I", len(z)) + z
        return web.Response(body=data, content_type="application/octet-stream", headers={"X-Clouds-Time": str(t)})
