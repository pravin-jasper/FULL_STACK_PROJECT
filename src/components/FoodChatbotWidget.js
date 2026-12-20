import React, { useEffect, useRef, useState } from 'react';
import { Headphones, MessageCircle, Send, UtensilsCrossed, X } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { apiRequest } from '../services/api';

export const FoodChatbotWidget = () => {
  const { user, addToCart, setSelectedProduct, setActivePage, setAccountTab, setAuthModalOpen, notifyToast } =
    useApp();
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [escalating, setEscalating] = useState(false);
  const [messages, setMessages] = useState([
    {
      role: 'assistant',
      message:
        'Hello! I am the HarvestBasket Food Assistant. Ask me about our 160 menu dishes, prices, ingredients, veg options, coupons, or your order status.',
    },
  ]);

  const scrollRef = useRef(null);
  const sessionId = useRef(`sess-${Math.random().toString(36).slice(2, 10)}`);

  useEffect(() => {
    if (!open) return;
    apiRequest(`/api/chatbot/history/?session_id=${sessionId.current}`)
      .then((hist) => {
        if (hist.length > 0) setMessages(hist);
      })
      .catch(() => {});
  }, [open, user]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [messages]);

  const sendMessage = async (text) => {
    if (!text.trim() || sending) return;
    const userMsg = { role: 'user', message: text.trim() };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setSending(true);
    try {
      const res = await apiRequest('/api/chatbot/message/', {
        method: 'POST',
        body: JSON.stringify({ message: text.trim(), session_id: sessionId.current }),
      });
      setMessages((prev) => [...prev, { role: 'assistant', message: res.reply, products: res.products }]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: 'assistant', message: 'Unable to check menu right now. Please try again.' },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleEscalateToHuman = async () => {
    if (!user) {
      setAuthModalOpen(true);
      notifyToast('Sign in to connect with a live support agent', 'info');
      return;
    }
    setEscalating(true);
    try {
      const lastUserMsg = [...messages].reverse().find((m) => m.role === 'user')?.message;
      await apiRequest('/api/chatbot/escalate/', {
        method: 'POST',
        body: JSON.stringify({
          summary: lastUserMsg ? `Food Bot Escalation: ${lastUserMsg.slice(0, 60)}` : 'Live Support Escalation',
          session_id: sessionId.current,
        }),
      });
      notifyToast('Escalated chat to human support team!', 'success');
      setOpen(false);
      setAccountTab('support');
      setActivePage('account');
    } catch (err) {
      notifyToast(err instanceof Error ? err.message : 'Unable to escalate chat', 'error');
    } finally {
      setEscalating(false);
    }
  };

  return (
    <div className="fixed bottom-5 right-5 z-40">
      {!open ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="flex items-center gap-2 rounded-full bg-[#263238] px-4 py-3 text-xs font-semibold text-white shadow-xl transition-transform hover:-translate-y-0.5 cursor-pointer"
        >
          <MessageCircle className="h-4 w-4 text-[#FFD166]" />
          <span>Food Assistant</span>
        </button>
      ) : (
        <div className="flex h-[500px] w-[360px] max-w-[92vw] flex-col overflow-hidden rounded-3xl border border-[#263238]/15 bg-[#FFF8ED] shadow-2xl">
          <div className="flex items-center justify-between bg-[#263238] px-4 py-3 text-white">
            <div className="flex items-center gap-2">
              <UtensilsCrossed className="h-4 w-4 text-[#FFD166]" />
              <div>
                <p className="text-xs font-bold">HarvestBasket Food Bot</p>
                <p className="text-[10px] text-white/70">Live SQLite menu &amp; orders only</p>
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={escalating}
                onClick={handleEscalateToHuman}
                title="Escalate to Live Human Support"
                className="inline-flex items-center gap-1 rounded-lg bg-[#FF8C42] px-2 py-1 text-[10px] font-semibold text-white hover:bg-[#e57630]"
              >
                <Headphones className="h-3 w-3" />
                <span>{escalating ? 'Sending...' : 'Human Help'}</span>
              </button>
              <button
                type="button"
                aria-label="Close food chatbot"
                onClick={() => setOpen(false)}
                className="rounded-full p-1 hover:bg-white/10"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          <div ref={scrollRef} className="flex-1 space-y-3 overflow-y-auto p-3.5 text-xs">
            {messages.map((m, idx) => (
              <div key={idx} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                <div
                  className={`max-w-[85%] whitespace-pre-line rounded-2xl px-3.5 py-2.5 leading-relaxed ${
                    m.role === 'user'
                      ? 'bg-[#2E8B57] text-white'
                      : 'border border-[#263238]/10 bg-white text-[#263238]'
                  }`}
                >
                  {m.message}
                </div>

                {m.products && m.products.length > 0 && (
                  <div className="mt-2 w-full space-y-1.5">
                    {m.products.map((p) => (
                      <div
                        key={p.id}
                        className="flex items-center gap-2 rounded-xl border border-[#263238]/10 bg-white p-2"
                      >
                        <img
                          src={p.image_url}
                          alt={p.name}
                          referrerPolicy="no-referrer"
                          className="h-10 w-12 rounded-lg object-cover"
                        />
                        <div className="min-w-0 flex-1">
                          <button
                            type="button"
                            onClick={() => setSelectedProduct(p)}
                            className="truncate text-left font-semibold text-[#263238] hover:text-[#2E8B57]"
                          >
                            {p.name}
                          </button>
                          <p className="font-mono text-[11px] text-[#263238]/70">
                            ₹{p.price} · {p.is_veg ? 'Veg' : 'Non-Veg'}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => addToCart(p.id, 1)}
                          className="rounded-lg bg-[#2E8B57] px-2.5 py-1 text-[11px] font-semibold text-white"
                        >
                          Add
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          {/* Quick prompts */}
          <div className="flex gap-1.5 overflow-x-auto border-t border-[#263238]/8 bg-white px-3 py-2">
            {['Veg Biryani price', 'Ingredients of Masala Dosa', 'Active coupons', 'My order status'].map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => sendMessage(q)}
                className="shrink-0 rounded-lg bg-[#FFF8ED] px-2.5 py-1 text-[11px] font-medium text-[#263238] hover:bg-[#FFD166]/40"
              >
                {q}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              sendMessage(input);
            }}
            className="flex items-center gap-2 border-t border-[#263238]/10 bg-white p-2.5"
          >
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about dishes, prices, orders..."
              className="flex-1 rounded-xl bg-[#FFF8ED] px-3 py-2 text-xs focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending}
              aria-label="Send message"
              className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#2E8B57] text-white hover:bg-[#247246]"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
