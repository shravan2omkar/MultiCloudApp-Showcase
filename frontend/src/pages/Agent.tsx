import { useCallback, useEffect, useState, type FormEvent } from "react";

import { apiFetch, errorMessage } from "../api";
import { Alert, Badge, Card, EmptyState, ErrorState, LoadingState, PageHeader } from "../components/ui";
import { formatDate } from "../format";
import type { AgentAnswer, AgentChatResponse, AgentStatusResponse } from "../types";

type TabKey = "ask" | "capabilities" | "faq" | "costs" | "approvals";

interface ConversationSummary {
  id: string;
  title: string;
  created_at: string | null;
  updated_at: string | null;
  message_count?: number;
  last_message_preview?: string;
}

interface ConversationMessage {
  id: string;
  role: string;
  agent: string | null;
  content: string;
  metadata: Record<string, unknown>;
  created_at: string | null;
}

interface CapabilityRow {
  id: string;
  name: string;
  category: string;
  description: string;
  implementation_status: string;
  configuration_status: string;
  configuration_detail?: string;
  operational_status: string;
  source_files: string[];
  config_keys: string[];
  dependencies: string[];
  test_files: string[];
  test_evidence: string[];
  security_implications: string;
  cost_implications: string;
  limitations: string;
  last_verification_date: string;
}

interface FaqItem {
  id: string;
  category: string;
  question: string;
  answer: string;
  sources: string[];
  capabilities?: string[];
}

interface CostAnalysis {
  query: string;
  title: string;
  checked_on?: string;
  classification: string;
  classifications?: string[];
  allowed_classifications?: string[];
  requested?: Array<Record<string, unknown>>;
  recommendations?: Array<Record<string, unknown>>;
  cheapest_viable?: Record<string, unknown> | null;
  paid_only_when?: string[];
  exchange_rate?: Record<string, unknown>;
  disclaimer?: string;
  sources?: string[];
  unverified?: boolean;
}

interface ApprovalRow {
  id: string;
  capability_id: string;
  title: string;
  status: string;
  proposal: Record<string, unknown>;
  decision_note: string | null;
  execution: Record<string, unknown>;
  verification: Record<string, unknown>;
  created_at: string | null;
  decided_at: string | null;
  executed_at: string | null;
  deployed: boolean;
}

function statusTone(status: string): "ok" | "warn" | "danger" | "neutral" | "info" {
  const value = status.toLowerCase();
  if (["implemented", "live", "configured", "approved", "ok", "verified"].includes(value)) return "ok";
  if (["partial", "configured_unverified", "unverified", "pending", "not_configured"].includes(value)) return "warn";
  if (["missing", "unavailable", "rejected", "error", "blocked", "failed"].includes(value)) return "danger";
  return "info";
}

function renderSourceLabel(source: Record<string, unknown>): string {
  const path = typeof source.path === "string" ? source.path : undefined;
  const url = typeof source.url === "string" ? source.url : undefined;
  const heading = typeof source.heading === "string" ? source.heading : undefined;
  const title = typeof source.title === "string" ? source.title : undefined;
  const label = heading || title || path || url || "source";
  return path ? `${label} (${path})` : label;
}

function AnswerView({ answer }: { answer: AgentAnswer }) {
  const proposal = (answer as Record<string, unknown>).approval_proposal as
    | { capability_id?: string; title?: string }
    | null
    | undefined;
  return (
    <article className="agent-answer" aria-label={`${answer.agent_label} answer`}>
      <div className="agent-answer-head">
        <Badge tone="info">{answer.agent_label}</Badge>
        <Badge tone={answer.grounded ? "ok" : "warn"}>{answer.grounded ? "Grounded" : "Ungrounded"}</Badge>
        <Badge tone="neutral">Confidence: {answer.confidence}</Badge>
        <Badge tone="neutral">Engine: {answer.engine}</Badge>
        {answer.llm?.used ? <Badge tone="warn">Details phrased by optional LLM</Badge> : null}
      </div>
      <div className="agent-answer-body">{answer.answer}</div>
      {answer.blocked_reasons?.length ? (
        <Alert tone="warning" title="Safety controls applied">
          {answer.blocked_reasons.join(", ")}
        </Alert>
      ) : null}
      {proposal?.capability_id ? (
        <Alert tone="info" title="Approval required for any implementation">
          Proposal: <strong>{proposal.title ?? proposal.capability_id}</strong>. Nothing is implemented, deployed,
          merged or purchased without explicit human approval.
        </Alert>
      ) : null}
      {answer.tool_calls?.length ? (
        <div className="agent-evidence">
          <h4>Tool calls</h4>
          <ul>
            {answer.tool_calls.map((call, index) => (
              <li key={`${call.tool ?? "tool"}-${index}`}>
                <code>{call.tool ?? "tool"}</code> - status {call.status ?? "unknown"}, executed{" "}
                {call.executed ? "yes" : "no"}: {call.summary ?? ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {answer.sources?.length ? (
        <details className="agent-evidence">
          <summary>Sources ({answer.sources.length})</summary>
          <ul>
            {answer.sources.map((source, index) => (
              <li key={`${renderSourceLabel(source as Record<string, unknown>)}-${index}`}>
                <code>{renderSourceLabel(source as Record<string, unknown>)}</code>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <p className="small muted">{answer.disclaimer}</p>
    </article>
  );
}

export default function AgentPage() {
  const [tab, setTab] = useState<TabKey>("ask");
  const [status, setStatus] = useState<AgentStatusResponse | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);

  const [agentChoice, setAgentChoice] = useState("auto");
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Array<{ role: string; content: string; meta?: AgentAnswer }>>([]);

  const [capabilities, setCapabilities] = useState<CapabilityRow[] | null>(null);
  const [capabilityError, setCapabilityError] = useState<string | null>(null);
  const [capabilityFilter, setCapabilityFilter] = useState("all");
  const [capabilityQuery, setCapabilityQuery] = useState("");

  const [faqQuery, setFaqQuery] = useState("");
  const [faqCategory, setFaqCategory] = useState("");
  const [faqItems, setFaqItems] = useState<FaqItem[] | null>(null);
  const [faqError, setFaqError] = useState<string | null>(null);

  const [costQuery, setCostQuery] = useState("");
  const [costData, setCostData] = useState<CostAnalysis | null>(null);
  const [costError, setCostError] = useState<string | null>(null);

  const [approvals, setApprovals] = useState<ApprovalRow[] | null>(null);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [approvalCapability, setApprovalCapability] = useState("distributed-tracing");
  const [approvalTitle, setApprovalTitle] = useState("");
  const [approvalBusy, setApprovalBusy] = useState(false);

  useEffect(() => {
    let active = true;
    (async () => {
      setLoadingStatus(true);
      try {
        const data = await apiFetch<AgentStatusResponse>("/api/agent/status");
        if (active) setStatus(data);
      } catch (err) {
        if (active) setStatusError(errorMessage(err));
      } finally {
        if (active) setLoadingStatus(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const loadConversations = useCallback(async () => {
    try {
      const data = await apiFetch<{ items: ConversationSummary[] }>("/api/agent/conversations");
      setConversations(data.items);
    } catch {
      setConversations([]);
    }
  }, []);

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  const loadCapabilities = useCallback(async () => {
    setCapabilityError(null);
    try {
      const data = await apiFetch<{ items: CapabilityRow[] }>("/api/agent/capabilities");
      setCapabilities(data.items);
    } catch (err) {
      setCapabilityError(errorMessage(err));
    }
  }, []);

  const loadFaq = useCallback(async () => {
    setFaqError(null);
    try {
      const params = new URLSearchParams();
      if (faqQuery.trim()) params.set("q", faqQuery.trim());
      if (faqCategory) params.set("category", faqCategory);
      const suffix = params.toString() ? `?${params.toString()}` : "";
      const data = await apiFetch<{ items: FaqItem[] }>(`/api/agent/faq${suffix}`);
      setFaqItems(data.items);
    } catch (err) {
      setFaqError(errorMessage(err));
    }
  }, [faqQuery, faqCategory]);

  const loadCosts = useCallback(async (query: string) => {
    setCostError(null);
    try {
      const params = new URLSearchParams();
      if (query.trim()) params.set("q", query.trim());
      const suffix = params.toString() ? `?${params.toString()}` : "";
      setCostData(await apiFetch<CostAnalysis>(`/api/agent/costs${suffix}`));
    } catch (err) {
      setCostError(errorMessage(err));
    }
  }, []);

  const loadApprovals = useCallback(async () => {
    setApprovalError(null);
    try {
      const data = await apiFetch<{ items: ApprovalRow[] }>("/api/agent/approvals");
      setApprovals(data.items);
    } catch (err) {
      setApprovalError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    if (tab === "capabilities" && capabilities === null) void loadCapabilities();
    if (tab === "faq" && faqItems === null) void loadFaq();
    if (tab === "costs" && costData === null) void loadCosts("");
    if (tab === "approvals" && approvals === null) void loadApprovals();
  }, [tab, capabilities, faqItems, costData, approvals, loadCapabilities, loadFaq, loadCosts, loadApprovals]);

  const llmConfigured = Boolean(status?.engine?.llm?.configured && status?.engine?.llm?.enabled);

  async function sendQuestion(question: string) {
    const trimmed = question.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setChatError(null);
    try {
      const body: Record<string, unknown> = { message: trimmed };
      if (conversationId) body.conversation_id = conversationId;
      if (agentChoice !== "auto") body.agent_hint = agentChoice;
      const response = await apiFetch<AgentChatResponse>("/api/agent/chat", { json: body });
      setMessages((prev) => [
        ...prev,
        { role: "user", content: trimmed },
        { role: "assistant", content: response.answer.answer, meta: response.answer },
      ]);
      setInput("");
      if (response.conversation?.id) setConversationId(response.conversation.id);
      void loadConversations();
    } catch (err) {
      setChatError(errorMessage(err));
    } finally {
      setSending(false);
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    await sendQuestion(input);
  }

  async function openConversation(id: string) {
    setChatError(null);
    try {
      const data = await apiFetch<{ conversation: ConversationSummary; messages: ConversationMessage[] }>(
        `/api/agent/conversations/${id}`,
      );
      setConversationId(id);
      setMessages(
        data.messages.map((message) => ({
          role: message.role,
          content: message.content,
          meta: message.role === "assistant" ? (message.metadata as unknown as AgentAnswer) : undefined,
        })),
      );
      setTab("ask");
    } catch (err) {
      setChatError(errorMessage(err));
    }
  }

  function startNewConversation() {
    setConversationId(null);
    setMessages([]);
    setChatError(null);
    setTab("ask");
  }

  async function deleteConversation(id: string) {
    try {
      await apiFetch(`/api/agent/conversations/${id}`, { method: "DELETE" });
      if (conversationId === id) startNewConversation();
      void loadConversations();
    } catch (err) {
      setChatError(errorMessage(err));
    }
  }

  async function createApproval(event: FormEvent) {
    event.preventDefault();
    setApprovalError(null);
    setApprovalBusy(true);
    try {
      await apiFetch("/api/agent/approvals", {
        json: {
          capability_id: approvalCapability.trim(),
          title: approvalTitle.trim() || undefined,
          conversation_id: conversationId || undefined,
        },
      });
      setApprovalTitle("");
      await loadApprovals();
    } catch (err) {
      setApprovalError(errorMessage(err));
    } finally {
      setApprovalBusy(false);
    }
  }

  async function decideApproval(id: string, decision: "approve" | "reject") {
    setApprovalError(null);
    setApprovalBusy(true);
    try {
      await apiFetch(`/api/agent/approvals/${id}/decision`, { json: { decision } });
      await loadApprovals();
    } catch (err) {
      setApprovalError(errorMessage(err));
    } finally {
      setApprovalBusy(false);
    }
  }

  async function executeApproval(id: string) {
    if (!window.confirm("Execute the approved allowlisted isolated prototype now? Nothing is deployed.")) return;
    setApprovalError(null);
    setApprovalBusy(true);
    try {
      await apiFetch(`/api/agent/approvals/${id}/execute`, { json: { confirm: true } });
      await loadApprovals();
    } catch (err) {
      setApprovalError(errorMessage(err));
    } finally {
      setApprovalBusy(false);
    }
  }

  const filteredCapabilities = (capabilities ?? []).filter((row) => {
    if (capabilityFilter !== "all" && row.implementation_status !== capabilityFilter) return false;
    const query = capabilityQuery.trim().toLowerCase();
    if (!query) return true;
    return `${row.id} ${row.name} ${row.category} ${row.description}`.toLowerCase().includes(query);
  });

  return (
    <div className="page agent-page">
      <PageHeader
        eyebrow="MultiCloudApp Intelligence"
        title="AI Engineering Assistant"
        description="Five specialized agents (Knowledge, Operations, Engineering, Cost Intelligence, Interview Coach) share one verified knowledge snapshot, capability registry, allowlisted read-only tools, approval workflow and audit trail. The deterministic engine works with no paid AI API; an optional LLM is only a phrasing layer."
      />

      {loadingStatus ? <LoadingState label="Loading agent status..." /> : null}
      {statusError ? <ErrorState message={statusError} /> : null}

      {status ? (
        <Alert
          tone={llmConfigured ? "info" : "success"}
          title={llmConfigured ? "Optional generative AI phrasing enabled" : "Knowledge and rule-based assistance active."}
        >
          {llmConfigured
            ? `An optional ${status.engine.llm.provider ?? "LLM"} provider is configured for low-risk knowledge phrasing. Failures fall back to the local deterministic engine.`
            : "Generative AI provider not configured. Answers come from the bundled repository snapshot, live read-only probes, the capability registry, dated cost research and the local rules engine."}
          {!status.enabled ? " AGENT_ENABLED=false: chat endpoints are disabled." : ""}
        </Alert>
      ) : null}

      <div className="segmented-control" role="tablist" aria-label="Agent views">
        {(
          [
            ["ask", "Ask"],
            ["capabilities", "Capability registry"],
            ["faq", "Knowledge & FAQ"],
            ["costs", "Cost intelligence"],
            ["approvals", "Approvals"],
          ] as Array<[TabKey, string]>
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`segment ${tab === key ? "segment-active" : ""}`}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "ask" ? (
        <div className="agent-layout">
          <Card
            title="Conversations"
            subtitle="Persisted per tenant; exportable as Markdown."
            actions={
              <button type="button" className="btn btn-secondary btn-small" onClick={startNewConversation}>
                New
              </button>
            }
          >
            {conversations.length === 0 ? (
              <p className="small muted">No saved conversations yet.</p>
            ) : (
              <ul className="conversation-list">
                {conversations.map((conversation) => (
                  <li key={conversation.id} className={conversationId === conversation.id ? "active" : ""}>
                    <button type="button" className="link-button" onClick={() => void openConversation(conversation.id)}>
                      {conversation.title}
                    </button>
                    <span className="small muted">
                      {conversation.message_count ?? 0} messages
                      {conversation.updated_at ? ` - ${formatDate(conversation.updated_at)}` : ""}
                    </span>
                    <button
                      type="button"
                      className="link-button small"
                      onClick={() => void deleteConversation(conversation.id)}
                    >
                      Delete
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <div className="agent-chat">
            <Card title="Ask MultiCloudApp Intelligence">
              <form className="form-stack" onSubmit={handleSubmit}>
                <label className="field">
                  <span>Route to agent</span>
                  <select value={agentChoice} onChange={(event) => setAgentChoice(event.target.value)}>
                    <option value="auto">Auto-route (recommended)</option>
                    {(status?.agents ?? []).map((agent) => (
                      <option key={agent.id} value={agent.id}>
                        {agent.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>Your question</span>
                  <textarea
                    rows={3}
                    maxLength={2000}
                    value={input}
                    placeholder="Ask about architecture, AWS/GCP/OCI connections, monitoring gaps, costs, implementation plans, approvals or interview preparation."
                    onChange={(event) => setInput(event.target.value)}
                  />
                </label>
                <div className="form-actions">
                  <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()}>
                    {sending ? "Consulting..." : "Send question"}
                  </button>
                </div>
              </form>
              {chatError ? <Alert tone="danger" title="Could not get an answer">{chatError}</Alert> : null}

              {status?.suggested_questions?.length ? (
                <div className="suggested-questions">
                  <p className="small muted">Suggested questions</p>
                  <div className="chip-row">
                    {status.suggested_questions.slice(0, 8).map((question) => (
                      <button
                        key={question}
                        type="button"
                        className="chip"
                        disabled={sending}
                        onClick={() => void sendQuestion(question)}
                      >
                        {question}
                      </button>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <div className="agent-messages" aria-live="polite">
              {messages.length === 0 ? (
                <EmptyState title="Ask a grounded question to get started">
                  Answers cite repository files, live probes or dated research. The agent never deploys, pushes, merges or
                  purchases.
                </EmptyState>
              ) : (
                messages.map((message, index) =>
                  message.role === "user" ? (
                    <div key={`${index}-user`} className="chat-bubble chat-bubble-user">
                      <strong>You</strong>
                      <p>{message.content}</p>
                    </div>
                  ) : message.meta ? (
                    <AnswerView key={`${index}-assistant`} answer={message.meta} />
                  ) : (
                    <div key={`${index}-assistant`} className="chat-bubble">
                      <p>{message.content}</p>
                    </div>
                  ),
                )
              )}
            </div>

            {status ? (
              <Card title="How this agent works" subtitle={status.final_deploy_note}>
                <p className="small muted">{status.engine.description}</p>
                <ol className="small">
                  {status.workflow.map((stage) => (
                    <li key={String(stage.id)}>
                      <strong>{String(stage.label ?? stage.id)}:</strong> {String(stage.description ?? "")}
                    </li>
                  ))}
                </ol>
                <p className="small muted">{status.engine.streaming_note}</p>
              </Card>
            ) : null}
          </div>
        </div>
      ) : null}

      {tab === "capabilities" ? (
        <Card
          title="Capability registry"
          subtitle="Implementation, configuration and operational status come from the bundled snapshot plus live runtime probes."
          actions={
            <button type="button" className="btn btn-secondary btn-small" onClick={() => void loadCapabilities()}>
              Refresh
            </button>
          }
        >
          {capabilityError ? <ErrorState message={capabilityError} /> : null}
          {capabilities === null && !capabilityError ? <LoadingState label="Loading capabilities..." /> : null}
          {capabilities ? (
            <>
              <div className="filter-row">
                <label className="field">
                  <span>Implementation status</span>
                  <select value={capabilityFilter} onChange={(event) => setCapabilityFilter(event.target.value)}>
                    <option value="all">All</option>
                    <option value="implemented">Implemented</option>
                    <option value="partial">Partial</option>
                    <option value="missing">Missing</option>
                  </select>
                </label>
                <label className="field">
                  <span>Search</span>
                  <input
                    type="search"
                    value={capabilityQuery}
                    placeholder="Filter capabilities"
                    onChange={(event) => setCapabilityQuery(event.target.value)}
                  />
                </label>
              </div>
              {filteredCapabilities.length === 0 ? (
                <EmptyState title="No capabilities match these filters" />
              ) : (
                <div className="capability-grid">
                  {filteredCapabilities.map((row) => (
                    <article key={row.id} className="capability-card">
                      <div className="capability-head">
                        <h3>{row.name}</h3>
                        <Badge tone={statusTone(row.implementation_status)}>
                          {row.implementation_status.toUpperCase()}
                        </Badge>
                      </div>
                      <p className="small muted">
                        {row.category} - {row.id}
                      </p>
                      <p>{row.description}</p>
                      <div className="chip-row">
                        <Badge tone={statusTone(row.configuration_status)}>
                          Config: {row.configuration_status}
                        </Badge>
                        <Badge tone="neutral">Operational: {row.operational_status}</Badge>
                        <Badge tone="neutral">Verified {row.last_verification_date}</Badge>
                      </div>
                      {row.configuration_detail ? <p className="small muted">{row.configuration_detail}</p> : null}
                      <details>
                        <summary>Evidence</summary>
                        <p className="small">
                          <strong>Sources:</strong> {row.source_files.join(", ") || "n/a"}
                        </p>
                        <p className="small">
                          <strong>Config keys:</strong> {row.config_keys.join(", ") || "n/a"}
                        </p>
                        <p className="small">
                          <strong>Dependencies:</strong> {row.dependencies.join(", ") || "n/a"}
                        </p>
                        <p className="small">
                          <strong>Test evidence:</strong> {row.test_evidence.join("; ") || "n/a"}
                        </p>
                      </details>
                      <p className="small">
                        <strong>Security:</strong> {row.security_implications}
                      </p>
                      <p className="small">
                        <strong>Cost:</strong> {row.cost_implications}
                      </p>
                      <p className="small">
                        <strong>Limitations:</strong> {row.limitations}
                      </p>
                    </article>
                  ))}
                </div>
              )}
            </>
          ) : null}
        </Card>
      ) : null}

      {tab === "faq" ? (
        <Card title="Knowledge & FAQ" subtitle="Searchable deterministic answers grounded in repository files and docs.">
          <form
            className="filter-row"
            onSubmit={(event) => {
              event.preventDefault();
              void loadFaq();
            }}
          >
            <label className="field">
              <span>Search</span>
              <input
                type="search"
                value={faqQuery}
                placeholder="Search knowledge and FAQ"
                onChange={(event) => setFaqQuery(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Category</span>
              <select value={faqCategory} onChange={(event) => setFaqCategory(event.target.value)}>
                <option value="">All categories</option>
                {(status?.faq_categories ?? []).map((category) => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </select>
            </label>
            <button type="submit" className="btn btn-secondary">
              Search
            </button>
          </form>
          {faqError ? <ErrorState message={faqError} /> : null}
          {faqItems === null && !faqError ? <LoadingState label="Loading FAQ..." /> : null}
          {faqItems && faqItems.length === 0 ? <EmptyState title="No FAQ entries matched" /> : null}
          {faqItems?.length ? (
            <ul className="faq-list">
              {faqItems.map((item) => (
                <li key={item.id}>
                  <div className="chip-row">
                    <Badge tone="info">{item.category}</Badge>
                  </div>
                  <h3>{item.question}</h3>
                  <p>{item.answer}</p>
                  {item.sources?.length ? (
                    <p className="small muted">Sources: {item.sources.join(", ")}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
        </Card>
      ) : null}

      {tab === "costs" ? (
        <Card
          title="Cost Intelligence"
          subtitle="Dated classification and INR estimates from bundled research. Always verify official pricing before committing."
        >
          <form
            className="filter-row"
            onSubmit={(event) => {
              event.preventDefault();
              void loadCosts(costQuery);
            }}
          >
            <label className="field">
              <span>Service, profile or question</span>
              <input
                type="search"
                value={costQuery}
                placeholder="e.g. Render, Supabase, Sentry, monitoring, LLM"
                onChange={(event) => setCostQuery(event.target.value)}
              />
            </label>
            <button type="submit" className="btn btn-primary">
              Analyse cost
            </button>
          </form>
          {costError ? <ErrorState message={costError} /> : null}
          {costData === null && !costError ? <LoadingState label="Loading cost analysis..." /> : null}
          {costData ? (
            <div className="agent-costs">
              {costData.unverified ? (
                <Alert tone="warning" title="Pricing unverified">
                  This request was not found in the dated research snapshot. Do not assume it is free.
                </Alert>
              ) : null}
              <h3>{costData.title}</h3>
              <div className="chip-row">
                <Badge tone={costData.classification.includes("FREE") ? "ok" : "warn"}>
                  {costData.classification}
                </Badge>
                {costData.checked_on ? <Badge tone="neutral">Pricing checked {costData.checked_on}</Badge> : null}
                <Badge tone="neutral">Target budget: INR 0</Badge>
              </div>
              {costData.cheapest_viable ? (
                <p>
                  <strong>Cheapest viable:</strong> {String(costData.cheapest_viable.service ?? "-")} (
                  {String(costData.cheapest_viable.classification ?? "-")})
                </p>
              ) : null}
              {costData.recommendations?.length ? (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Service</th>
                        <th>Classification</th>
                        <th>USD / month</th>
                        <th>INR / month estimate</th>
                        <th>Summary</th>
                      </tr>
                    </thead>
                    <tbody>
                      {costData.recommendations.map((row, index) => (
                        <tr key={`${String(row.id ?? index)}`}>
                          <td>{String(row.service ?? row.id ?? "-")}</td>
                          <td>{String(row.classification ?? "-")}</td>
                          <td>{row.usd_monthly === null || row.usd_monthly === undefined ? "-" : String(row.usd_monthly)}</td>
                          <td>
                            {row.inr_monthly_estimate === null || row.inr_monthly_estimate === undefined
                              ? "-"
                              : String(row.inr_monthly_estimate)}
                          </td>
                          <td>{String(row.summary ?? "")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
              {costData.paid_only_when?.length ? (
                <>
                  <h4>Paid only when</h4>
                  <ul>
                    {costData.paid_only_when.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                </>
              ) : null}
              {costData.disclaimer ? <p className="small muted">{costData.disclaimer}</p> : null}
              {costData.sources?.length ? (
                <p className="small muted">Sources: {costData.sources.join(", ")}</p>
              ) : null}
            </div>
          ) : null}
        </Card>
      ) : null}

      {tab === "approvals" ? (
        <div className="agent-layout">
          <Card title="Request approval" subtitle="Approval is bound to the exact proposal, user and tenant.">
            <form className="form-stack" onSubmit={createApproval}>
              <label className="field">
                <span>Capability ID</span>
                <input
                  type="text"
                  required
                  value={approvalCapability}
                  onChange={(event) => setApprovalCapability(event.target.value)}
                />
              </label>
              <label className="field">
                <span>Title (optional)</span>
                <input
                  type="text"
                  maxLength={200}
                  value={approvalTitle}
                  placeholder="Specific change proposal"
                  onChange={(event) => setApprovalTitle(event.target.value)}
                />
              </label>
              <button type="submit" className="btn btn-primary" disabled={approvalBusy}>
                Create pending approval
              </button>
            </form>
            <p className="small muted">
              Pending requests cannot be executed. After explicit approval, execution requires a separate confirm and runs
              only an allowlisted isolated prototype; it never deploys, pushes or merges.
            </p>
          </Card>

          <Card
            title="Approval requests"
            subtitle="Every create, decision and execution attempt is written to the audit log."
            actions={
              <button type="button" className="btn btn-secondary btn-small" onClick={() => void loadApprovals()}>
                Refresh
              </button>
            }
          >
            {approvalError ? <ErrorState message={approvalError} /> : null}
            {approvals === null && !approvalError ? <LoadingState label="Loading approvals..." /> : null}
            {approvals && approvals.length === 0 ? <EmptyState title="No approval requests yet" /> : null}
            {approvals?.length ? (
              <div className="approval-list">
                {approvals.map((approval) => (
                  <article key={approval.id} className="approval-card">
                    <div className="capability-head">
                      <h3>{approval.title}</h3>
                      <Badge tone={statusTone(approval.status)}>{approval.status.toUpperCase()}</Badge>
                    </div>
                    <p className="small muted">
                      Capability: {approval.capability_id} - Created {formatDate(approval.created_at)} - Deployed:{" "}
                      {approval.deployed ? "yes" : "no"}
                    </p>
                    {approval.status === "pending" ? (
                      <div className="form-actions">
                        <button
                          type="button"
                          className="btn btn-primary btn-small"
                          disabled={approvalBusy}
                          onClick={() => void decideApproval(approval.id, "approve")}
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-small"
                          disabled={approvalBusy}
                          onClick={() => void decideApproval(approval.id, "reject")}
                        >
                          Reject
                        </button>
                      </div>
                    ) : null}
                    {approval.status === "approved" ? (
                      <div className="form-actions">
                        <button
                          type="button"
                          className="btn btn-primary btn-small"
                          disabled={approvalBusy}
                          onClick={() => void executeApproval(approval.id)}
                        >
                          Execute approved isolated prototype
                        </button>
                      </div>
                    ) : null}
                    {approval.decision_note ? (
                      <p className="small">Decision note: {approval.decision_note}</p>
                    ) : null}
                    {Object.keys(approval.execution ?? {}).length ? (
                      <details>
                        <summary>Execution evidence</summary>
                        <pre className="small">{JSON.stringify(approval.execution, null, 2)}</pre>
                      </details>
                    ) : null}
                  </article>
                ))}
              </div>
            ) : null}
          </Card>
        </div>
      ) : null}
    </div>
  );
}
