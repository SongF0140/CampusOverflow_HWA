import { apiFetch } from "./client";

export interface AgentSandboxItem {
  key: string;
  name: string;
  purpose: string;
  boundary: string;
  mode: "manual";
}

export interface AgentSandboxList {
  items: AgentSandboxItem[];
  online_probe: boolean;
}

export function fetchAgentSandboxes() {
  return apiFetch<AgentSandboxList>("/governance/agent/sandboxes");
}
