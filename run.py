import uvicorn
from app.core.config import settings

if __name__ == "__main__":
    ssl_options = {}
    if settings.ssl_certfile or settings.ssl_keyfile:
        if not settings.ssl_certfile or not settings.ssl_keyfile:
            raise RuntimeError("SSL_CERTFILE and SSL_KEYFILE must be configured together")
        ssl_options = {
            "ssl_certfile": settings.ssl_certfile,
            "ssl_keyfile": settings.ssl_keyfile,
            "ssl_ca_certs": settings.ssl_ca_certs,
            "ssl_cert_reqs": settings.ssl_cert_reqs,
        }
    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.app_env == "development",
        **ssl_options,
    )
