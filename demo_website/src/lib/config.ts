export function getDemoConfig() {
  const env = (name: string, fallback: string) => (import.meta.env?.[name] as string | undefined) || fallback
  return {
    apiBase: "/api", // proxied by Vite to ops(8081) and memory(8000)
    useMock: false,
    tenantId: env("VITE_TENANT_ID", "test_tenant"),
    userId: env("VITE_USER_ID", "subject_1"),
    memoryDomain: env("VITE_MEMORY_DOMAIN", "general"),
    defaultVideoPath: env("VITE_VIDEO_PATH", "/home/boshenzh/Projects/MOYAN_AGENT_INFRA/demo/data/Jian.mp4"),
    defaultRunId: env("VITE_RUN_ID", "Jian.mp4"),
    apiKey: env("VITE_API_KEY", ""),
    pollIntervalMs: Number(env("VITE_POLL_INTERVAL_MS", "1800")),
    enableQA: false
  }
}
