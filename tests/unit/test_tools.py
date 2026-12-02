import httpx
import pytest

from pulseops_ai.tools.logs import LokiClient, compress_lines
from pulseops_ai.tools.prometheus import PrometheusClient


def _prom(values: dict[str, str | None]) -> PrometheusClient:
    def handler(request: httpx.Request) -> httpx.Response:
        q = request.url.params["query"]
        key = "p95" if "histogram_quantile" in q else "err" if "5.." in q else "rate"
        v = values[key]
        result = [] if v is None else [{"value": [0, v]}]
        return httpx.Response(200, json={"data": {"result": result}})

    return PrometheusClient(transport=httpx.MockTransport(handler))


def test_service_metrics_parsed():
    m = _prom({"rate": "12.5", "err": "0.4", "p95": "0.3"}).service_metrics("demo-shop")
    assert m == {"request_rate": 12.5, "error_ratio": 0.4, "p95_latency_s": 0.3}


def test_missing_error_series_with_traffic_means_zero_errors():
    m = _prom({"rate": "5", "err": None, "p95": "0.1"}).service_metrics("demo-shop")
    assert m["error_ratio"] == 0.0


def test_nan_becomes_none():
    m = _prom({"rate": "NaN", "err": "NaN", "p95": "NaN"}).service_metrics("demo-shop")
    assert m["request_rate"] is None and m["p95_latency_s"] is None


@pytest.mark.parametrize("bad", ['x"} or vector(1) #', "a b", "", "x" * 100])
def test_invalid_service_names_rejected(bad):
    with pytest.raises(ValueError):
        _prom({"rate": "1", "err": "0", "p95": "0"}).service_metrics(bad)


def test_compress_lines_collapses_duplicates():
    out = compress_lines(["ERROR a"] * 5 + ["WARN b"])
    assert out == ["ERROR a (x5)", "WARN b"]


def test_loki_client_flattens_streams_and_validates_name():
    def handler(request: httpx.Request) -> httpx.Response:
        assert 'service="demo-shop"' in request.url.params["query"]
        data = {"data": {"result": [{"values": [["1", "ERROR boom"], ["2", "ERROR boom"]]}]}}
        return httpx.Response(200, json=data)

    client = LokiClient(transport=httpx.MockTransport(handler))
    assert client.fetch("demo-shop") == ["ERROR boom (x2)"]
    with pytest.raises(ValueError):
        client.fetch('x"}')
