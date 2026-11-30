import { useCallback, useState } from "react";
import { api } from "../../api";
import type { CopilotConversation } from "../../copilotTypes";
import { renewForCopilot } from "../../auth";

function reasonOf(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed";
}

// The sidebar's conversations, the current turn and the actions a handler takes.
// The sign-in is renewed before a message or an answer and is never kept here.
export function useCopilot() {
  const [conversations, setConversations] = useState<CopilotConversation[]>([]);
  const [currentId, setCurrentId] = useState<string>();
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string>();
  const [sending, setSending] = useState(false);

  const load = useCallback(async () => {
    const found = await api.listCopilotConversations();
    setConversations(found);
    if (currentId) return;
    if (found.length === 0) {
      const created = await api.createCopilotConversation();
      setConversations([created]);
      setCurrentId(created.conversation_id);
    } else {
      setCurrentId(found[0].conversation_id);
    }
  }, [currentId]);

  const start = useCallback(() => {
    void load().catch((reason: unknown) => {
      setError(reasonOf(reason));
    });
  }, [load]);

  const poll = useCallback((id: string) => {
    void api
      .getCopilotConversation(id)
      .then((fresh) => {
        setConversations((before) =>
          before.map((item) => (item.conversation_id === id ? fresh : item)),
        );
      })
      .catch((reason: unknown) => {
        setError(reasonOf(reason));
      });
  }, []);

  const refresh = useCallback(async (id: string) => {
    const fresh = await api.getCopilotConversation(id);
    const all = await api.listCopilotConversations();
    setConversations(
      all.map((item) => (item.conversation_id === id ? fresh : item)),
    );
  }, []);

  const choose = useCallback((id: string) => {
    setCurrentId(id);
    setError(undefined);
  }, []);

  const send = useCallback(async () => {
    if (!currentId || !message.trim()) return;
    const text = message;
    setMessage("");
    setSending(true);
    setError(undefined);
    try {
      await renewForCopilot();
      await api.postCopilotMessage(currentId, text);
      await refresh(currentId);
    } catch (reason) {
      setError(reasonOf(reason));
    } finally {
      setSending(false);
    }
  }, [currentId, message, refresh]);

  const answer = useCallback(
    async (decision: "sign_off" | "cancel") => {
      if (!currentId) return;
      setSending(true);
      setError(undefined);
      try {
        await renewForCopilot();
        await api.answerCopilotConfirmation(currentId, decision);
        await refresh(currentId);
      } catch (reason) {
        setError(reasonOf(reason));
      } finally {
        setSending(false);
      }
    },
    [currentId, refresh],
  );

  const newConversation = useCallback(async () => {
    try {
      const created = await api.createCopilotConversation();
      setConversations((before) => [created, ...before]);
      setCurrentId(created.conversation_id);
      setError(undefined);
    } catch (reason) {
      setError(reasonOf(reason));
    }
  }, []);

  return {
    conversations,
    currentId,
    message,
    setMessage,
    error,
    sending,
    start,
    poll,
    choose,
    send,
    answer,
    newConversation,
  };
}
