from prometheus_client import Counter, Histogram


HTTP_REQUESTS = Counter(
    "ada_gateway_http_requests_total",
    "Total HTTP requests handled by the gateway",
    ["method", "path", "status"],
)
HTTP_ERRORS = Counter(
    "ada_gateway_http_errors_total",
    "Total HTTP requests that raised an application exception",
    ["method", "path"],
)
HTTP_LATENCY = Histogram(
    "ada_gateway_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)
VOICE_MESSAGES = Counter("voice_messages_total", "Inbound voice messages processed")
STT_FAILURES = Counter("stt_failures_total", "Voice transcription failures")
TTS_FAILURES = Counter("tts_failures_total", "Voice synthesis failures")
VOICE_PIPELINE_SECONDS = Histogram("voice_pipeline_seconds", "Voice pipeline duration")