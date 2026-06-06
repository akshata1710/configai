import http from "k6/http";
import { check, sleep } from "k6";
import { Rate, Trend } from "k6/metrics";

const errorRate = new Rate("errors");
const mcpLatency = new Trend("mcp_latency");

export const options = {
  stages: [
    { duration: "30s", target: 20  },  // ramp up
    { duration: "60s", target: 60  },  // sustained load
    { duration: "30s", target: 100 },  // stress
    { duration: "30s", target: 0   },  // ramp down
  ],
  thresholds: {
    // Pipeline fails if these are breached
    http_req_duration: ["p(95)<100"],   // all infra endpoints < 100ms p95
    mcp_latency:       ["p(95)<3000"],  // MCP/LLM < 3s p95 (network-bound)
    errors:            ["rate<0.01"],   // < 1% error rate
  },
};

const BASE = __ENV.BASE_URL || "http://localhost:8080";
const TOKEN = __ENV.JWT_TOKEN || "test_token";

const headers = {
  Authorization: `Bearer ${TOKEN}`,
  "Content-Type": "application/json",
};

export default function () {
  const scenario = Math.random();

  if (scenario < 0.35) {
    // GET config — most frequent operation
    const res = http.get(
      `${BASE}/api/configs?service=payments-api&env=prod`,
      { headers }
    );
    check(res, { "config 200": (r) => r.status === 200 });
    errorRate.add(res.status !== 200);

  } else if (scenario < 0.65) {
    // GET metrics
    const res = http.get(
      `${BASE}/api/metrics/percentiles?service=payments-api&metric_name=request_latency_ms&hours=1&percentile=95`,
      { headers }
    );
    check(res, { "metrics 200": (r) => r.status === 200 });
    errorRate.add(res.status !== 200);

  } else if (scenario < 0.85) {
    // POST RAG search
    const res = http.post(
      `${BASE}/rag/search`,
      JSON.stringify({ query: "high latency payments", top_k: 3 }),
      { headers }
    );
    check(res, { "rag 200": (r) => r.status === 200 });
    errorRate.add(res.status !== 200);

  } else {
    // POST MCP query — slowest (LLM call)
    const start = Date.now();
    const res = http.post(
      `${BASE}/mcp/query`,
      JSON.stringify({ question: "What is the current p95 latency for payments-api?" }),
      { headers, timeout: "10s" }
    );
    mcpLatency.add(Date.now() - start);
    check(res, { "mcp 200": (r) => r.status === 200 });
    errorRate.add(res.status !== 200);
  }

  sleep(0.1);
}
