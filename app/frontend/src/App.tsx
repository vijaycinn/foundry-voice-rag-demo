import React, { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  Cpu,
  ExternalLink,
  HelpCircle,
  Maximize2,
  MessageSquare,
  Mic,
  MicOff,
  Moon,
  Network,
  Search,
  Send,
  Square,
  Sun,
  Ticket,
  Trash2,
  Volume2,
  Wrench,
  X,
} from "lucide-react";
import { VoiceLiveEngine } from "./audio/voiceEngine";
import { FAQ_ITEMS, FaqItem } from "./data/faqData";
import {
  AppConfig,
  ChatTurn,
  Citation,
  ServiceTicket,
  ToolTrace,
  VoiceState,
} from "./types";

function nowLabel(): string {
  return new Date().toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function App() {
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [mainTab, setMainTab] = useState<"chat" | "architecture" | "faq">("chat");
  const [faqCategory, setFaqCategory] = useState<"All" | FaqItem["category"]>("All");
  const [faqQuery, setFaqQuery] = useState<string>("");
  const [schematicExpanded, setSchematicExpanded] = useState<boolean>(false);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [selectedVoice, setSelectedVoice] = useState<string>(
    "en-US-Ava:DragonHDLatestNeural"
  );
  const [messages, setMessages] = useState<ChatTurn[]>([]);
  const [streamingAssistant, setStreamingAssistant] = useState<string>("");
  const [input, setInput] = useState<string>("");
  const [sending, setSending] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [micLevel, setMicLevel] = useState<number>(0);
  const [muted, setMuted] = useState<boolean>(false);

  const [citations, setCitations] = useState<Citation[]>([]);
  const [highlightedChunk, setHighlightedChunk] = useState<string | null>(null);
  const [toolTraces, setToolTraces] = useState<ToolTrace[]>([]);
  const [tickets, setTickets] = useState<ServiceTicket[]>([]);
  const [activeTab, setActiveTab] = useState<"citations" | "tools" | "tickets">(
    "citations"
  );

  const voiceRef = useRef<VoiceLiveEngine | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  useEffect(() => {
    if (!schematicExpanded) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSchematicExpanded(false);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [schematicExpanded]);

  const refreshTickets = async () => {
    try {
      const res = await fetch("/api/tickets");
      if (res.ok) {
        const data = await res.json();
        setTickets(data.tickets || []);
      }
    } catch {
      // ignore transient network errors
    }
  };

  useEffect(() => {
    fetch("/api/config")
      .then((r) => r.json())
      .then((data: AppConfig) => {
        setConfig(data);
        if (data.default_voice) setSelectedVoice(data.default_voice);
      })
      .catch(() => setErrorMsg("Unable to load backend configuration."));
    refreshTickets();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streamingAssistant]);

  const mergeCitations = (incoming: Citation[]) => {
    if (!incoming.length) return;
    setCitations((prev) => {
      const map = new Map<string, Citation>();
      for (const c of prev) map.set(c.chunk_id, c);
      for (const c of incoming) map.set(c.chunk_id, c);
      return Array.from(map.values()).reverse();
    });
  };

  const toggleVoice = async () => {
    setErrorMsg(null);
    if (voiceState !== "idle") {
      voiceRef.current?.stop();
      voiceRef.current = null;
      return;
    }

    const engine = new VoiceLiveEngine({
      onStateChange: (s) => setVoiceState(s),
      onMicLevel: (lvl) => setMicLevel(lvl),
      onUserTranscript: (text) => {
        setMessages((prev) => [
          ...prev,
          {
            id: crypto.randomUUID(),
            role: "user",
            content: text,
            mode: "voice",
            timestamp: nowLabel(),
          },
        ]);
      },
      onAssistantDelta: (partial) => setStreamingAssistant(partial),
      onAssistantDone: (fullText) => {
        setStreamingAssistant("");
        setMessages((prev) => [
          ...prev,
          {
            id: crypto.randomUUID(),
            role: "assistant",
            content: fullText,
            mode: "voice",
            model: config?.voice_live_model || "foundry-voice-rag-agent",
            timestamp: nowLabel(),
          },
        ]);
        refreshTickets();
        fetch("/api/mcp-calls")
          .then((r) => (r.ok ? r.json() : null))
          .then((data) => {
            if (!data?.calls?.length) return;
            setToolTraces((prev) => {
              const existing = new Set(prev.map((p) => p.id));
              const incoming: ToolTrace[] = data.calls
                .filter((c: { id: string }) => !existing.has(c.id))
                .map((c: Omit<ToolTrace, "source">) => ({
                  ...c,
                  tool: `foundry->mcp.${c.tool}`,
                  source: "voice" as const,
                }));
              return incoming.length ? [...incoming, ...prev] : prev;
            });
          })
          .catch(() => {});
      },
      onToolStarted: ({ call_id, tool, arguments: args }) => {
        setActiveTab("tools");
        setToolTraces((prev) => [
          {
            id: call_id || crypto.randomUUID(),
            tool,
            arguments: args,
            status: "running",
            summary: "Executing live tool...",
            source: "voice",
            timestamp: nowLabel(),
          },
          ...prev,
        ]);
      },
      onToolCompleted: ({
        call_id,
        tool,
        arguments: args,
        status,
        duration_ms,
        summary,
        result,
      }) => {
        setToolTraces((prev) => {
          const idx = prev.findIndex((t) => t.id === call_id);
          const updated: ToolTrace = {
            id: call_id || crypto.randomUUID(),
            tool,
            arguments: args,
            status,
            duration_ms,
            summary,
            result,
            source: "voice",
            timestamp: nowLabel(),
          };
          if (idx >= 0) {
            const copy = [...prev];
            copy[idx] = updated;
            return copy;
          }
          return [updated, ...prev];
        });
        if (tool === "create_service_ticket" || tool === "lookup_service_ticket") {
          refreshTickets();
        }
      },
      onCitations: (incoming) => {
        mergeCitations(incoming);
        setActiveTab("citations");
      },
      onError: (msg) => setErrorMsg(msg),
    });

    voiceRef.current = engine;
    await engine.start(selectedVoice);
  };

  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    voiceRef.current?.setMuted(next);
  };

  const handleVoiceChange = (voiceId: string) => {
    setSelectedVoice(voiceId);
    voiceRef.current?.changeVoice(voiceId);
  };

  const sendMessage = async (textOverride?: string) => {
    const text = (textOverride ?? input).trim();
    if (!text || sending) return;
    setErrorMsg(null);
    setInput("");

    // If a live Voice session is open, send directly over Voice Live so assistant speaks back too
    if (voiceRef.current?.isActive()) {
      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "user",
          content: text,
          mode: "text",
          timestamp: nowLabel(),
        },
      ]);
      voiceRef.current.sendText(text);
      return;
    }

    const userTurn: ChatTurn = {
      id: crypto.randomUUID(),
      role: "user",
      content: text,
      mode: "text",
      timestamp: nowLabel(),
    };
    const nextHistory = [...messages, userTurn];
    setMessages(nextHistory);
    setSending(true);

    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          messages: nextHistory.map((m) => ({ role: m.role, content: m.content })),
        }),
      });
      if (!resp.ok) {
        const detail = await resp.text();
        throw new Error(detail || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      const newCitations: Citation[] = data.citations || [];
      mergeCitations(newCitations);

      const newTraces: ToolTrace[] = (data.tool_traces || []).map(
        (t: Omit<ToolTrace, "source" | "timestamp">) => ({
          ...t,
          source: "text" as const,
          timestamp: nowLabel(),
        })
      );
      if (newTraces.length) {
        setToolTraces((prev) => [...newTraces.reverse(), ...prev]);
        if (
          newTraces.some(
            (t) =>
              t.tool === "create_service_ticket" || t.tool === "lookup_service_ticket"
          )
        ) {
          refreshTickets();
        }
        if (newCitations.length) {
          setActiveTab("citations");
        } else {
          setActiveTab("tools");
        }
      }

      setMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: data.reply || "(Empty response)",
          mode: "text",
          model: data.model,
          latency_ms: data.latency_ms,
          citationIds: newCitations.map((c) => c.chunk_id),
          toolCount: newTraces.length,
          timestamp: nowLabel(),
        },
      ]);
    } catch (err) {
      setErrorMsg(
        `Chat request failed: ${err instanceof Error ? err.message : String(err)}`
      );
    } finally {
      setSending(false);
    }
  };

  const clearConversation = () => {
    setMessages([]);
    setStreamingAssistant("");
    setCitations([]);
    setToolTraces([]);
    setHighlightedChunk(null);
    setErrorMsg(null);
  };

  const focusCitation = (chunkId: string) => {
    setActiveTab("citations");
    setHighlightedChunk(chunkId);
  };

  const voiceStatusText: Record<VoiceState, string> = {
    idle: "Voice idle · Click Start Live Voice for bidirectional audio",
    connecting: "Connecting to Microsoft Foundry Voice Live...",
    listening: "Live · Listening (speak naturally or type below)",
    "user-speaking": "Hearing you · Barge-in active",
    "assistant-speaking": "Assistant speaking · Speak anytime to interrupt",
    "tool-running": "Executing server-side RAG / action tool...",
  };

  const meterHeights = [0.35, 0.7, 1.0, 0.85, 0.5, 0.9, 0.4].map((w) =>
    Math.max(4, Math.round(4 + micLevel * 18 * w))
  );

  return (
    <div className="shell">
      <header className="mast">
        <div className="mast-left">
          <div className="kicker">
            <span className={voiceState === "idle" ? "dot-live" : "dot-signal"} />
            <span>
              Microsoft Foundry · {config?.foundry_project || "ghcp-harness-poc"} ·{" "}
              {config?.foundry_region || "westus"} · Entra ID Keyless
            </span>
          </div>
          <h1 className="mast-title">
            {config?.title || "Foundry Voice & RAG Assistant"}
          </h1>
        </div>

        <div className="mast-controls">
          <div className="nav-tabs" role="tablist" aria-label="Workspace view">
            <button
              role="tab"
              aria-selected={mainTab === "chat"}
              className={`nav-tab ${mainTab === "chat" ? "active" : ""}`}
              onClick={() => setMainTab("chat")}
            >
              <MessageSquare size={14} /> Live Assistant
            </button>
            <button
              role="tab"
              aria-selected={mainTab === "architecture"}
              className={`nav-tab ${mainTab === "architecture" ? "active" : ""}`}
              onClick={() => setMainTab("architecture")}
            >
              <Network size={14} /> Architecture Schematic
            </button>
            <button
              role="tab"
              aria-selected={mainTab === "faq"}
              className={`nav-tab ${mainTab === "faq" ? "active" : ""}`}
              onClick={() => setMainTab("faq")}
            >
              <HelpCircle size={14} /> FAQ
            </button>
          </div>

          <select
            aria-label="Select Voice Live neural voice"
            className="control-select"
            value={selectedVoice}
            onChange={(e) => handleVoiceChange(e.target.value)}
          >
            {(config?.voices || []).map((v) => (
              <option key={v.id} value={v.id}>
                Voice: {v.label}
              </option>
            ))}
          </select>

          <button className="btn-ghost" onClick={clearConversation} title="Clear chat">
            <Trash2 size={14} /> Clear
          </button>

          <button
            className="btn-ghost"
            onClick={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
            title="Toggle light/dark theme"
          >
            {theme === "light" ? <Moon size={14} /> : <Sun size={14} />}
            {theme === "light" ? "Dark" : "Light"}
          </button>
        </div>
      </header>

      {mainTab === "architecture" ? (
        <main className="schematic-workspace" aria-label="Architecture schematic">
          <div className="schematic-toolbar">
            <div className="schematic-meta">
              <span className="ev-title">Interactive Solution Schematic (Archify)</span>
              <span className="ev-sub">
                Use Guided Views (01–04), Play Story, Live Trace, or Enlarge Full Screen to walk through how Browser AudioWorklets, Container Apps, Foundry Voice Live, GPT-5, and Azure AI Search connect.
              </span>
            </div>
            <div className="schematic-actions">
              <button
                className="btn-voice"
                onClick={() => setSchematicExpanded(true)}
              >
                <Maximize2 size={14} /> Enlarge Full Screen
              </button>
              <a
                className="btn-ghost"
                href="/architecture-schematic.html"
                target="_blank"
                rel="noopener noreferrer"
                style={{ textDecoration: "none" }}
              >
                <ExternalLink size={14} /> Open Standalone
              </a>
            </div>
          </div>

          <div className="schematic-frame-wrap">
            <iframe
              className="schematic-frame"
              src="/architecture-schematic.html"
              title="Microsoft Foundry Voice and RAG Architecture Schematic"
            />
          </div>
        </main>
      ) : mainTab === "faq" ? (
        <main className="faq-workspace" aria-label="Architecture FAQ">
          <div className="faq-toolbar">
            <div className="faq-filters" role="group" aria-label="Filter FAQ by category">
              {(["All", "Voice & Agents", "AI Search & RAG", "MCP & Tools", "Security & Cloud"] as const).map(
                (cat) => (
                  <button
                    key={cat}
                    className={`faq-filter-btn ${faqCategory === cat ? "active" : ""}`}
                    onClick={() => setFaqCategory(cat)}
                  >
                    {cat}
                  </button>
                )
              )}
            </div>
            <div className="faq-search-wrap">
              <Search size={14} />
              <input
                type="search"
                className="faq-search"
                value={faqQuery}
                onChange={(e) => setFaqQuery(e.target.value)}
                placeholder="Search FAQ (e.g., Voice Mode, Foundry IQ, MCP, GCC)..."
                aria-label="Search FAQ"
              />
            </div>
          </div>

          <div className="faq-grid">
            {FAQ_ITEMS.filter((item) => {
              const matchCat = faqCategory === "All" || item.category === faqCategory;
              const q = faqQuery.trim().toLowerCase();
              const matchText =
                !q ||
                item.question.toLowerCase().includes(q) ||
                item.answer.toLowerCase().includes(q) ||
                item.takeaway.toLowerCase().includes(q);
              return matchCat && matchText;
            }).map((item, idx) => (
              <article key={item.id} className="faq-card">
                <div className="faq-card-head">
                  <span className="script-num">{String(idx + 1).padStart(2, "0")}</span>
                  <span className="chip-tag">{item.category}</span>
                </div>
                <h2 className="faq-q">{item.question}</h2>
                <p className="faq-a">{item.answer}</p>
                <div className="faq-foot">
                  <span className="faq-takeaway">
                    <strong>Key point:</strong> {item.takeaway}
                  </span>
                  {item.docUrl && (
                    <a
                      className="faq-link"
                      href={item.docUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {item.docLabel || "Microsoft Learn"} <ExternalLink size={12} />
                    </a>
                  )}
                </div>
              </article>
            ))}
          </div>
        </main>
      ) : (
      <main className="workspace">
        {/* Left: Unified Text + Voice Chat Stage */}
        <section className="stage" aria-label="Conversation">
          <div className="prompt-strip">
            {(config?.sample_prompts || []).map((sp) => (
              <button
                key={sp.label}
                className="prompt-chip"
                onClick={() => sendMessage(sp.prompt)}
                disabled={sending}
              >
                <span className="chip-tag">{sp.badge}</span>
                <span>{sp.label}</span>
              </button>
            ))}
          </div>

          <div className="timeline">
            {messages.length === 0 && !streamingAssistant ? (
              <div className="empty-state">
                <h2 className="empty-title">
                  Text &amp; Real-Time Voice over Private Enterprise Knowledge
                </h2>
                <p className="empty-sub">
                  Ask a question by typing below, clicking any sample scenario above, or
                  starting a live voice conversation. Every turn uses the same Azure AI
                  Search hybrid index and server-side action tools with zero credentials in
                  the browser.
                </p>
                <div className="cap-grid">
                  <div className="cap-card live-accent">
                    <div className="cap-label">Real-Time Voice Live</div>
                    <div className="cap-text">
                      24 kHz PCM16 WebSocket audio with server VAD, noise suppression, HD
                      neural voices, and instant barge-in.
                    </div>
                  </div>
                  <div className="cap-card">
                    <div className="cap-label">Hybrid Vector + Semantic RAG</div>
                    <div className="cap-text">
                      Queries Azure AI Search with 1,536-dim embeddings and surfaces
                      verifiable verbatim source excerpts.
                    </div>
                  </div>
                  <div className="cap-card">
                    <div className="cap-label">Live Tool Execution</div>
                    <div className="cap-text">
                      Looks up and creates Service Desk tickets and runs live Azure
                      deployment cost estimates in real time.
                    </div>
                  </div>
                </div>

                <div className="script-box">
                  <div className="script-head">
                    <span className="script-title">Live Demo Script — 5 Actions to Try</span>
                    <span className="ev-sub">Click any step to run it live (use Clear anytime to return here)</span>
                  </div>
                  <ol className="script-list">
                    <li className="script-item">
                      <span className="script-num">01</span>
                      <div className="script-body">
                        <div className="script-step-title">
                          Hybrid RAG &amp; Verifiable Citations <span className="chip-tag">RAG</span>
                        </div>
                        <div className="script-step-desc">
                          Ask about IT Service Desk P1/P2 SLAs &amp; VPN onboarding. Point out the <strong>Citations</strong> tab showing exact Azure AI Search passages and relevance scores.
                        </div>
                      </div>
                      <button
                        className="btn-ghost"
                        disabled={sending}
                        onClick={() =>
                          sendMessage(
                            "What are our IT Service Desk P1 and P2 response and resolution SLA targets, and how does VPN onboarding work?"
                          )
                        }
                      >
                        Run Step
                      </button>
                    </li>
                    <li className="script-item">
                      <span className="script-num">02</span>
                      <div className="script-body">
                        <div className="script-step-title">
                          Live Service Ticket Lookup <span className="chip-tag">Tool Read</span>
                        </div>
                        <div className="script-step-desc">
                          Query live status of <code>SR-1042</code> and <code>SR-1045</code>. Open the <strong>Tools</strong> tab to show arguments, execution latency, and raw JSON.
                        </div>
                      </div>
                      <button
                        className="btn-ghost"
                        disabled={sending}
                        onClick={() =>
                          sendMessage("Check the live status of service tickets SR-1042 and SR-1045.")
                        }
                      >
                        Run Step
                      </button>
                    </li>
                    <li className="script-item">
                      <span className="script-num">03</span>
                      <div className="script-body">
                        <div className="script-step-title">
                          Create a Ticket &amp; Mutate Live State <span className="chip-tag">Action</span>
                        </div>
                        <div className="script-step-desc">
                          Create a P2 ticket for Alex Rivera in Public Works, then click the <strong>Live Data</strong> tab to watch <code>SR-1046</code> appear with auto-calculated SLA targets.
                        </div>
                      </div>
                      <button
                        className="btn-ghost"
                        disabled={sending}
                        onClick={() =>
                          sendMessage(
                            "Create a P2 high-priority ticket for Alex Rivera in Public Works for a GIS mobile sync outage."
                          )
                        }
                      >
                        Run Step
                      </button>
                    </li>
                    <li className="script-item">
                      <span className="script-num">04</span>
                      <div className="script-body">
                        <div className="script-step-title">
                          Bidirectional Voice Live &amp; Barge-In <span className="chip-tag">Voice</span>
                        </div>
                        <div className="script-step-desc">
                          Start Live Voice and ask: <em>&ldquo;What approvals are needed for a $40,000 software purchase?&rdquo;</em> Interrupt mid-sentence to show barge-in, or switch HD voices in the top bar.
                        </div>
                      </div>
                      <button className="btn-ghost" onClick={toggleVoice}>
                        {voiceState === "idle" ? "Start Voice" : "Stop Voice"}
                      </button>
                    </li>
                    <li className="script-item">
                      <span className="script-num">05</span>
                      <div className="script-body">
                        <div className="script-step-title">
                          Walk Through the Wired Architecture <span className="chip-tag">Schematic</span>
                        </div>
                        <div className="script-step-desc">
                          Open <strong>Architecture Schematic</strong>, step through Guided Views 01–04 (or <strong>Play Story</strong>), and click <strong>Enlarge Full Screen</strong> to talk around the keyless Entra ID design.
                        </div>
                      </div>
                      <button
                        className="btn-ghost"
                        onClick={() => setMainTab("architecture")}
                      >
                        Open Tab
                      </button>
                    </li>
                  </ol>
                </div>
              </div>
            ) : (
              <>
                {messages.map((m) => (
                  <article key={m.id} className={`msg ${m.role}`}>
                    <div className="msg-meta">
                      <span>{m.role === "user" ? "You" : "Assistant"}</span>
                      <span>·</span>
                      <span>{m.mode === "voice" ? "Voice Live" : "Text Chat"}</span>
                      {m.model && (
                        <>
                          <span>·</span>
                          <span>{m.model}</span>
                        </>
                      )}
                      {typeof m.latency_ms === "number" && (
                        <>
                          <span>·</span>
                          <span>{(m.latency_ms / 1000).toFixed(2)}s</span>
                        </>
                      )}
                      <span>·</span>
                      <span>{m.timestamp}</span>
                    </div>
                    <div className="msg-bubble">{m.content}</div>
                    {m.citationIds && m.citationIds.length > 0 && (
                      <div className="cite-row">
                        {m.citationIds.map((cid, idx) => (
                          <button
                            key={cid}
                            className="cite-pill"
                            onClick={() => focusCitation(cid)}
                            title={`Inspect passage ${cid}`}
                          >
                            <BookOpen size={11} /> [{idx + 1}] {cid.slice(0, 34)}
                          </button>
                        ))}
                      </div>
                    )}
                  </article>
                ))}

                {streamingAssistant && (
                  <article className="msg assistant streaming">
                    <div className="msg-meta">
                      <span>Assistant</span>
                      <span>·</span>
                      <span>Speaking live...</span>
                    </div>
                    <div className="msg-bubble">{streamingAssistant}</div>
                  </article>
                )}

                {sending && (
                  <article className="msg assistant">
                    <div className="msg-meta">
                      <span>Assistant</span>
                      <span>·</span>
                      <span>Searching knowledge base &amp; executing tools...</span>
                    </div>
                    <div className="msg-bubble">Thinking with {config?.chat_model || "gpt-5"}...</div>
                  </article>
                )}
              </>
            )}
            <div ref={bottomRef} />
          </div>

          {errorMsg && (
            <div className="error-banner" role="alert">
              <span>{errorMsg}</span>
              <button className="btn-ghost" onClick={() => setErrorMsg(null)}>
                Dismiss
              </button>
            </div>
          )}

          <div className="composer-wrap">
            <div className="voice-bar">
              <div className="voice-left">
                <button
                  className={`btn-voice ${voiceState !== "idle" ? "active" : ""}`}
                  onClick={toggleVoice}
                  disabled={voiceState === "connecting"}
                >
                  {voiceState === "idle" ? (
                    <>
                      <Mic size={15} /> Start Live Voice
                    </>
                  ) : (
                    <>
                      <Square size={14} /> End Voice Session
                    </>
                  )}
                </button>

                {voiceState !== "idle" && (
                  <button className="btn-ghost" onClick={toggleMute}>
                    {muted ? <MicOff size={14} /> : <Volume2 size={14} />}
                    {muted ? "Unmute" : "Mute Mic"}
                  </button>
                )}

                {voiceState !== "idle" && (
                  <div className="meter" aria-label="Microphone level">
                    {meterHeights.map((h, i) => (
                      <span
                        key={i}
                        className="meter-bar"
                        style={{ height: `${h}px` }}
                      />
                    ))}
                  </div>
                )}
              </div>

              <div className="voice-status">
                <span
                  className={
                    voiceState === "idle" ? "dot-live" : "dot-signal"
                  }
                />
                <span>{voiceStatusText[voiceState]}</span>
              </div>
            </div>

            <form
              className="input-row"
              onSubmit={(e) => {
                e.preventDefault();
                sendMessage();
              }}
            >
              <input
                className="chat-input"
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder={
                  voiceState !== "idle"
                    ? "Type to send a message into the active Voice Live session..."
                    : "Ask about IT SLAs, procurement rules, Azure architecture, or create a support ticket..."
                }
                disabled={sending}
              />
              <button
                className="btn-send"
                type="submit"
                disabled={sending || !input.trim()}
              >
                <Send size={14} /> Send
              </button>
            </form>
          </div>
        </section>

        {/* Right: Evidence, Tool Traces & Live Tickets Inspector */}
        <aside className="inspector" aria-label="Grounding and tool telemetry">
          <div className="tab-bar" role="tablist">
            <button
              role="tab"
              aria-selected={activeTab === "citations"}
              className={`tab-btn ${activeTab === "citations" ? "active" : ""}`}
              onClick={() => setActiveTab("citations")}
            >
              <BookOpen size={14} /> Citations
              <span className="count-badge">{citations.length}</span>
            </button>
            <button
              role="tab"
              aria-selected={activeTab === "tools"}
              className={`tab-btn ${activeTab === "tools" ? "active" : ""}`}
              onClick={() => setActiveTab("tools")}
            >
              <Wrench size={14} /> Tools
              <span className="count-badge">{toolTraces.length}</span>
            </button>
            <button
              role="tab"
              aria-selected={activeTab === "tickets"}
              className={`tab-btn ${activeTab === "tickets" ? "active" : ""}`}
              onClick={() => setActiveTab("tickets")}
            >
              <Ticket size={14} /> Live Data
              <span className="count-badge">{tickets.length}</span>
            </button>
          </div>

          <div className="inspector-body">
            {activeTab === "citations" && (
              <>
                {citations.length === 0 ? (
                  <div className="evidence-card">
                    <div className="ev-title">No passages retrieved yet</div>
                    <p className="ev-content">
                      Ask any policy, SLA, procurement, or architecture question to see
                      real-time hybrid vector + semantic citations from Azure AI Search.
                    </p>
                  </div>
                ) : (
                  citations.map((c) => (
                    <div
                      key={c.chunk_id}
                      className={`evidence-card ${
                        highlightedChunk === c.chunk_id ? "highlight" : ""
                      }`}
                    >
                      <div className="ev-head">
                        <div>
                          <div className="ev-title">{c.title}</div>
                          <div className="ev-sub">
                            {c.category} · {c.section} · {c.source_file}
                          </div>
                        </div>
                        <span className="ev-score">score {c.score.toFixed(3)}</span>
                      </div>
                      <div className="ev-content">{c.content}</div>
                    </div>
                  ))
                )}
              </>
            )}

            {activeTab === "tools" && (
              <>
                {toolTraces.length === 0 ? (
                  <div className="evidence-card">
                    <div className="ev-title">No tool invocations yet</div>
                    <p className="ev-content">
                      When the assistant queries Azure AI Search, looks up or creates a
                      service ticket, or estimates Azure sizing, live arguments, latency,
                      and payloads appear here.
                    </p>
                  </div>
                ) : (
                  toolTraces.map((t) => (
                    <div key={t.id} className="evidence-card">
                      <div className="ev-head">
                        <div>
                          <div className="ev-title mono">{t.tool}</div>
                          <div className="ev-sub">
                            {t.source.toUpperCase()} · {t.timestamp}
                          </div>
                        </div>
                        <span
                          className={`ev-score ${t.status === "error" ? "err" : ""}`}
                        >
                          {t.status === "running"
                            ? "running..."
                            : `${t.duration_ms ?? 0} ms`}
                        </span>
                      </div>
                      <div className="ev-content">{t.summary}</div>
                      <pre className="ev-json">
                        {JSON.stringify(
                          { arguments: t.arguments, result: t.result },
                          null,
                          2
                        )}
                      </pre>
                    </div>
                  ))
                )}
              </>
            )}

            {activeTab === "tickets" && (
              <>
                <div className="evidence-card">
                  <div className="ev-head">
                    <div className="ev-title">
                      <Cpu size={13} style={{ marginRight: 6, verticalAlign: -2 }} />
                      Connected Foundry Stack
                    </div>
                    <span className="ev-score">Keyless Entra ID</span>
                  </div>
                  <table className="kv-table">
                    <tbody>
                      <tr>
                        <td>Project</td>
                        <td>{config?.foundry_project || "ghcp-harness-poc"}</td>
                      </tr>
                      <tr>
                        <td>Text Model</td>
                        <td>{config?.chat_model || "gpt-5"}</td>
                      </tr>
                      <tr>
                        <td>Voice Live</td>
                        <td>{config?.voice_live_model || "gpt-realtime-2.1-datazone"}</td>
                      </tr>
                      <tr>
                        <td>Embeddings</td>
                        <td>{config?.embedding_model || "text-embedding-3-small"}</td>
                      </tr>
                      <tr>
                        <td>Search Index</td>
                        <td>{config?.search_index || "foundry-voice-rag-index"}</td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                {tickets.map((tk) => (
                  <div key={tk.ticket_id} className="evidence-card">
                    <div className="ev-head">
                      <div>
                        <div className="ev-title">
                          <span className="mono">{tk.ticket_id}</span> · {tk.title}
                        </div>
                        <div className="ev-sub">
                          {tk.requester} · {tk.department} · {tk.status}
                        </div>
                      </div>
                      <span className={`ev-score prio-${tk.priority}`}>
                        {tk.priority}
                      </span>
                    </div>
                    <div className="ev-content">
                      SLA: {tk.sla_response} response / {tk.sla_resolution} resolution ·{" "}
                      {tk.notes}
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>
        </aside>
      </main>
      )}

      {schematicExpanded && (
        <div
          className="lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Enlarged Architecture Schematic"
          onClick={(e) => {
            if (e.target === e.currentTarget) setSchematicExpanded(false);
          }}
        >
          <div className="lightbox-panel">
            <div className="lightbox-bar">
              <div className="lightbox-title">
                <Network size={15} />
                <span>Microsoft Foundry Voice &amp; RAG Architecture — Presentation View</span>
                <span className="ev-sub">(Press Esc to close · Use zoom/pan &amp; Guided Views inside)</span>
              </div>
              <div className="schematic-actions">
                <a
                  className="btn-ghost"
                  href="/architecture-schematic.html"
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ textDecoration: "none" }}
                >
                  <ExternalLink size={14} /> New Tab
                </a>
                <button
                  className="btn-voice active"
                  onClick={() => setSchematicExpanded(false)}
                >
                  <X size={14} /> Close Full Screen
                </button>
              </div>
            </div>
            <iframe
              className="lightbox-frame"
              src="/architecture-schematic.html"
              title="Enlarged Microsoft Foundry Voice and RAG Architecture Schematic"
            />
          </div>
        </div>
      )}
    </div>
  );
}
