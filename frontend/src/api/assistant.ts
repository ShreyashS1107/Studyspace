import { API_BASE_URL } from "./health";

export interface CitationItem {
  document_id: string;
  document_title: string;
  original_filename: string;
  chunk_id: string;
  segment_id: string;
  locator_type: string;
  locator_index: number;
  locator_label: string | null;
  snippet: string;
}

export interface AssistantStatusResponse {
  subject_id: string;
  provider: string;
  model: string;
  configured: boolean;
}

export interface Conversation {
  id: string;
  subject_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  retrieval_meta: Record<string, unknown> | null;
  created_at: string;
}

export interface ConversationDetailResponse {
  conversation: Conversation;
  messages: ConversationMessage[];
}

export interface AskResponse {
  user_message: ConversationMessage;
  assistant_message: ConversationMessage;
  citations: CitationItem[];
}

async function parseOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // Keep HTTP status fallback.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

const subjectBase = (subjectId: string) =>
  `${API_BASE_URL}/api/subjects/${encodeURIComponent(subjectId)}`;

export async function getAssistantStatus(
  subjectId: string,
  signal?: AbortSignal,
): Promise<AssistantStatusResponse> {
  const response = await fetch(`${subjectBase(subjectId)}/assistant/status`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseOrThrow<AssistantStatusResponse>(response);
}

export async function listConversations(
  subjectId: string,
  signal?: AbortSignal,
): Promise<Conversation[]> {
  const response = await fetch(`${subjectBase(subjectId)}/conversations`, {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  return parseOrThrow<Conversation[]>(response);
}

export async function createConversation(
  subjectId: string,
  title = "New Conversation",
): Promise<Conversation> {
  const response = await fetch(`${subjectBase(subjectId)}/conversations`, {
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  return parseOrThrow<Conversation>(response);
}

export async function getConversationDetail(
  subjectId: string,
  conversationId: string,
  signal?: AbortSignal,
): Promise<ConversationDetailResponse> {
  const response = await fetch(
    `${subjectBase(subjectId)}/conversations/${encodeURIComponent(conversationId)}`,
    {
      method: "GET",
      headers: { Accept: "application/json" },
      signal,
    },
  );
  return parseOrThrow<ConversationDetailResponse>(response);
}

export async function sendConversationMessage(
  subjectId: string,
  conversationId: string,
  content: string,
): Promise<AskResponse> {
  const response = await fetch(
    `${subjectBase(subjectId)}/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    },
  );
  return parseOrThrow<AskResponse>(response);
}

export async function deleteConversation(
  subjectId: string,
  conversationId: string,
): Promise<void> {
  const response = await fetch(
    `${subjectBase(subjectId)}/conversations/${encodeURIComponent(conversationId)}`,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
  );
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Keep fallback.
    }
    throw new Error(detail);
  }
}
