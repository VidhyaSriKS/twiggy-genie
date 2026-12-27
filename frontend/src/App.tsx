import { useEffect, useRef, useState } from "react";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

interface ToolTrace {
  name: string;
  args: Record<string, unknown>;
}

interface ChatMsg {
  role: "user" | "assistant";
  content: string;
  tools?: ToolTrace[];
}

interface CartItem {
  dish_id: string;
  name: string;
  quantity: number;
  line_total: number;
}

interface CartState {
  restaurant?: { id: string; name: string } | null;
  items: CartItem[];
  total_amount: number;
  eta_minutes: number;
}

interface UserProfile {
  email: string;
  name: string;
  city: string;
  diet: string;
  allergens: string[];
  budget: number;
  mcp_token?: string;
}

export function App() {
  const [token, setToken] = useState<string>(() => localStorage.getItem("tg_token") || "");
  const [user, setUser] = useState<UserProfile | null>(null);
  const [authMode, setAuthMode] = useState<"login" | "signup">("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState("");
  const [authError, setAuthError] = useState("");

  const [messages, setMessages] = useState<ChatMsg[]>([
    {
      role: "assistant",
      content: "Hi! I'm Genie. Tell me what you're craving, your budget, or any spice/time preferences.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [cart, setCart] = useState<CartState>({ items: [], total_amount: 0, eta_minutes: 0 });
  const [activeOrder, setActiveOrder] = useState<{ order_id: string; status: string; total_amount: number } | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    if (!token) return;
    fetch(`${API_BASE}/api/profile`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setUser)
      .catch(() => {
        localStorage.removeItem("tg_token");
        setToken("");
      });
    fetch(`${API_BASE}/api/cart`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setCart(d));
  }, [token]);

  async function handleAuth(e: React.FormEvent) {
    e.preventDefault();
    setAuthError("");
    const url = authMode === "signup" ? `${API_BASE}/api/auth/signup` : `${API_BASE}/api/auth/login`;
    const body =
      authMode === "signup"
        ? {
            email,
            password,
            city,
            diet,
            allergens: allergens
              .split(",")
              .map((s) => s.trim())
              .filter(Boolean),
          }
        : { email, password };

    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (!res.ok) {
      setAuthError(data.detail || "Authentication failed");
      return;
    }
    localStorage.setItem("tg_token", data.token);
    setEmail("");
    setPassword("");
    setToken(data.token);
  }

  async function sendMessage(text?: string) {
    const msgText = (text ?? input).trim();
    if (!msgText || loading) return;
    setInput("");
    setLoading(true);

    const history = messages.map((m) => ({ role: m.role, content: m.content }));
    setMessages((prev) => [...prev, { role: "user", content: msgText }, { role: "assistant", content: "", tools: [] }]);

    try {
      const res = await fetch(`${API_BASE}/api/chat/stream`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message: msgText, history }),
      });

      const reader = res.body?.getReader();
      const decoder = new TextDecoder();
      if (!reader) return;

      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          if (!line.startsWith("data: ")) continue;
          const evt = JSON.parse(line.slice(6));
          if (evt.type === "tool_call") {
            setMessages((prev) => {
              const copy = [...prev];
              const last = copy[copy.length - 1];
              last.tools = [...(last.tools || []), { name: evt.name, args: evt.args }];
              return copy;
            });
          } else if (evt.type === "token") {
            setMessages((prev) => {
              const copy = [...prev];
              copy[copy.length - 1].content += evt.content;
              return copy;
            });
          } else if (evt.type === "cart_update" && evt.cart) {
            setCart(evt.cart);
          } else if (evt.type === "tool_result" && evt.name === "place_order" && evt.result?.order_id) {
            setActiveOrder({
              order_id: evt.result.order_id,
              status: evt.result.status,
              total_amount: evt.result.total_amount,
            });
          }
        }
      }
    } finally {
      setLoading(false);
    }
  }

  if (!token) {
    return (
      <form className="auth-box" onSubmit={handleAuth}>
        <h2 style={{ margin: 0, color: "#ea580c" }}>Twiggy Genie</h2>
        <p style={{ margin: 0, color: "#64748b", fontSize: "0.9rem" }}>
          {authMode === "signup" ? "Create your profile" : "Sign in to your account"}
        </p>
        {authError && <div style={{ color: "#dc2626", fontSize: "0.85rem" }}>{authError}</div>}
        <input type="email" placeholder="Email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <input type="password" placeholder="Password" value={password} onChange={(e) => setPassword(e.target.value)} required />
        {authMode === "signup" && (
          <>
            <select value={city} onChange={(e) => setCity(e.target.value)}>
              {["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"].map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
            <select value={diet} onChange={(e) => setDiet(e.target.value)}>
              <option value="veg">Vegetarian</option>
              <option value="jain">Jain</option>
              <option value="eggetarian">Eggetarian</option>
              <option value="nonveg">Non-Veg</option>
            </select>
            <input
              type="text"
              placeholder="Allergens (comma-separated, e.g. peanuts, dairy)"
              value={allergens}
              onChange={(e) => setAllergens(e.target.value)}
            />
          </>
        )}
        <button className="btn" type="submit">{authMode === "signup" ? "Sign Up" : "Log In"}</button>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setAuthMode(authMode === "signup" ? "login" : "signup")}
        >
          {authMode === "signup" ? "Already have an account? Log In" : "Need an account? Sign Up"}
        </button>
      </form>
    );
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">Twiggy Genie</div>
        <div style={{ display: "flex", gap: 12, alignItems: "center", fontSize: "0.85rem" }}>
          {user && (
            <span>
              {user.city} · <strong>{user.diet}</strong>
              {user.allergens?.length ? ` · No ${user.allergens.join(", ")}` : ""}
            </span>
          )}
          <button
            className="btn btn-secondary"
            onClick={() => {
              localStorage.removeItem("tg_token");
              setToken("");
              setUser(null);
              setEmail("");
              setPassword("");
              setAuthError("");
              setCart({ items: [], total_amount: 0, eta_minutes: 0 });
              setActiveOrder(null);
              setMessages([
                {
                  role: "assistant",
                  content: "Hi! I'm Genie. Tell me what you're craving, your budget, or any spice/time preferences.",
                },
              ]);
            }}
          >
            Logout
          </button>
        </div>
      </header>

      <div className="main-grid">
        <section className="chat-pane">
          <div className="messages">
            {messages.map((m, idx) => (
              <div key={idx} className={`msg ${m.role}`}>
                {m.tools && m.tools.length > 0 && (
                  <div className="tool-trace">
                    {m.tools.map((t, ti) => (
                      <span key={ti} className="tool-pill">{t.name}</span>
                    ))}
                  </div>
                )}
                {m.content || (loading && idx === messages.length - 1 ? "Thinking..." : "")}
              </div>
            ))}
            <div ref={bottomRef} />
          </div>

          <div className="chat-input-bar">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && sendMessage()}
              placeholder="e.g. Order something spicy under ₹300 that arrives in 30 mins..."
            />
            <button className="btn" onClick={() => sendMessage()} disabled={loading}>
              Send
            </button>
          </div>
        </section>

        <aside className="side-pane">
          <div className="card">
            <h3>Live Cart</h3>
            {cart.restaurant && (
              <div style={{ fontSize: "0.85rem", color: "#64748b", marginBottom: 8 }}>
                From <strong>{cart.restaurant.name}</strong> · ETA {cart.eta_minutes} mins
              </div>
            )}
            {cart.items.length === 0 ? (
              <div style={{ color: "#94a3b8", fontSize: "0.9rem" }}>Your cart is empty.</div>
            ) : (
              <>
                {cart.items.map((item) => (
                  <div key={item.dish_id} className="cart-item">
                    <span>{item.quantity}x {item.name}</span>
                    <span>₹{item.line_total}</span>
                  </div>
                ))}
                <div style={{ display: "flex", justifyContent: "space-between", marginTop: 10, fontWeight: 700 }}>
                  <span>Total</span>
                  <span>₹{cart.total_amount}</span>
                </div>
              </>
            )}
          </div>

          {activeOrder && (
            <div className="card">
              <h3>Order {activeOrder.order_id}</h3>
              <div style={{ fontSize: "0.9rem", color: "#ea580c", fontWeight: 600 }}>
                Status: {activeOrder.status}
              </div>
              <div style={{ fontSize: "0.85rem", color: "#64748b", marginTop: 4 }}>
                Total: ₹{activeOrder.total_amount}
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

export default App;
