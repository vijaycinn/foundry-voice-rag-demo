export interface Citation {
  chunk_id: string;
  title: string;
  section: string;
  category: string;
  source_file: string;
  content: string;
  score: number;
}

export interface ToolTrace {
  id: string;
  tool: string;
  arguments: Record<string, unknown>;
  status: "running" | "ok" | "error";
  duration_ms?: number;
  summary: string;
  result?: unknown;
  source: "text" | "voice";
  timestamp: string;
}

export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode: "text" | "voice";
  model?: string;
  latency_ms?: number;
  citationIds?: string[];
  toolCount?: number;
  timestamp: string;
}

export interface ServiceTicket {
  ticket_id: string;
  title: string;
  requester: string;
  department: string;
  priority: string;
  status: string;
  assigned_to: string;
  sla_response: string;
  sla_resolution: string;
  updated_at: string;
  notes: string;
}

export interface VoiceOption {
  id: string;
  label: string;
}

export interface SamplePrompt {
  label: string;
  prompt: string;
  badge: string;
}

export interface AppConfig {
  title: string;
  foundry_project: string;
  foundry_region: string;
  chat_model: string;
  embedding_model: string;
  voice_live_model: string;
  search_index: string;
  default_voice: string;
  voices: VoiceOption[];
  tools: { name: string; description: string }[];
  sample_prompts: SamplePrompt[];
}

export type VoiceState =
  | "idle"
  | "connecting"
  | "listening"
  | "user-speaking"
  | "assistant-speaking"
  | "tool-running";
