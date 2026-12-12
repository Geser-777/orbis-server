import asyncio
from aiohttp import web
from config.logger import setup_logging
from core.api.ota_handler import OTAHandler
from core.api.vision_handler import VisionHandler
from core.api.orbis_clouds import OrbisClouds
from core.api.orbis_sun import OrbisSun

TAG = __name__


class SimpleHttpServer:
    def __init__(self, config: dict):
        self.config = config
        self.logger = setup_logging()
        self.ota_handler = OTAHandler(config)
        self.vision_handler = VisionHandler(config)
        self.orbis_clouds = OrbisClouds()
        self.orbis_sun = OrbisSun()

    async def _orbis_universe_list(self, request):
        """Orbis: список роликов «Вселенной» — порядок и названия из titles.json (студия), размер — чтобы кноб сверил карту."""
        import json, os
        d = os.path.join(os.environ.get("LOCALAPPDATA", "data"), "orbis-server", "cache", "universe")
        tp = os.path.join(d, "titles.json")
        titles = json.load(open(tp, encoding="utf-8")) if os.path.exists(tp) else {}
        clips = []
        for name, title in titles.items():
            p = os.path.join(d, name + ".ouv")
            if os.path.exists(p):
                clips.append({"name": name, "title": title, "size": os.path.getsize(p)})
        return web.json_response({"clips": clips}, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    async def _orbis_universe(self, request):
        """Orbis: ролик «Вселенной» <имя>.ouv из %LOCALAPPDATA%/orbis-server/cache/universe (tools/make_universe_clip.py)."""
        import os, re
        name = request.match_info.get("name", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.ouv", name):
            return web.Response(status=404)
        path = os.path.join(os.environ.get("LOCALAPPDATA", "data"), "orbis-server", "cache", "universe", name)
        if not os.path.exists(path):
            return web.Response(status=404)
        return web.FileResponse(path)

    def _get_websocket_url(self, local_ip: str, port: int) -> str:
        """获取websocket地址

        Args:
            local_ip: 本地IP地址
            port: 端口号

        Returns:
            str: websocket地址
        """
        server_config = self.config["server"]
        websocket_config = server_config.get("websocket")

        if websocket_config and "你" not in websocket_config:
            return websocket_config
        else:
            return f"ws://{local_ip}:{port}/xiaozhi/v1/"

    async def start(self):
        try:
            server_config = self.config["server"]
            read_config_from_api = self.config.get("read_config_from_api", False)
            host = server_config.get("ip", "0.0.0.0")
            port = int(server_config.get("http_port", 8003))

            if port:
                app = web.Application()

                if not read_config_from_api:
                    # 如果没有开启智控台，只是单模块运行，就需要再添加简单OTA接口，用于下发websocket接口
                    app.add_routes(
                        [
                            web.get("/xiaozhi/ota/", self.ota_handler.handle_get),
                            web.post("/xiaozhi/ota/", self.ota_handler.handle_post),
                            web.options(
                                "/xiaozhi/ota/", self.ota_handler.handle_options
                            ),
                            # 下载接口，仅提供 data/bin/*.bin 下载
                            web.get(
                                "/xiaozhi/ota/download/{filename}",
                                self.ota_handler.handle_download,
                            ),
                            web.options(
                                "/xiaozhi/ota/download/{filename}",
                                self.ota_handler.handle_options,
                            ),
                        ]
                    )
                # 添加路由
                app.add_routes(
                    [
                        web.get("/mcp/vision/explain", self.vision_handler.handle_get),
                        web.post(
                            "/mcp/vision/explain", self.vision_handler.handle_post
                        ),
                        web.options(
                            "/mcp/vision/explain", self.vision_handler.handle_options
                        ),
                        # Orbis: живые облака для «Планеты» кноба (под /xiaozhi/ota — туннель Cloudflare пускает сюда только его)
                        web.get("/xiaozhi/ota/orbis/clouds", self.orbis_clouds.handle_get),
                        web.get("/xiaozhi/ota/orbis/sun", self.orbis_sun.handle_get),
                        # Orbis: ролики окна «Вселенная» (кноб качает на SD-карту) — из кэша, файлом целиком
                        web.get("/xiaozhi/ota/orbis/universe/list", self._orbis_universe_list),
                        web.get("/xiaozhi/ota/orbis/universe/{name}", self._orbis_universe),
                    ]
                )

                # 运行服务
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, host, port)
                await site.start()
                asyncio.create_task(self.orbis_clouds.run())     # Orbis: облака — сервер берёт сам, раз в час
                asyncio.create_task(self.orbis_sun.run())        # Orbis: Солнце — сам, раз в 30 мин (+ архив 27 дней)

                # 保持服务运行
                while True:
                    await asyncio.sleep(3600)  # 每隔 1 小时检查一次
        except Exception as e:
            self.logger.bind(tag=TAG).error(f"HTTP服务器启动失败: {e}")
            import traceback

            self.logger.bind(tag=TAG).error(f"错误堆栈: {traceback.format_exc()}")
            raise
