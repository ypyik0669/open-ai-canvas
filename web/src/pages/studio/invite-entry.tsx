import { useState } from "react";
import { createRoot } from "react-dom/client";
import { Alert, Button, ConfigProvider, Input } from "antd";
import { ArrowRight } from "lucide-react";
import { getAntThemeConfig } from "@/lib/app-theme";
import { studio } from "@/services/api/studio";
import "antd/dist/reset.css";
import "@/styles/globals.css";
import "./studio.css";

const invitation = new URLSearchParams(location.hash.slice(1)).get("invite") || "";
if (location.hash) history.replaceState(null, "", location.pathname);
const dark = window.matchMedia("(prefers-color-scheme: dark)").matches;
document.documentElement.classList.toggle("dark", dark);
function Invitation() {
    const [invite, setInvite] = useState(invitation);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    return (
        <ConfigProvider theme={getAntThemeConfig(dark)}>
            <main className="studio-invite">
                <section>
                    <img src="/logo.svg" alt="" width="40" height="40" />
                    <h1>加入 Framehouse 工作室</h1>
                    <p>用工作室邀请进入自己的画布，与导演协作，使用团队共享模型。</p>
                    <form
                        onSubmit={async (e) => {
                            e.preventDefault();
                            if (busy || !invite.trim()) return;
                            setBusy(true);
                            setError("");
                            try {
                                await studio.join(invite.trim());
                                location.replace("/canvas");
                            } catch (err) {
                                setError(err instanceof Error ? err.message : "登录失败，请重试。");
                                setBusy(false);
                            }
                        }}
                    >
                        <label htmlFor="studio-invitation">邀请码</label>
                        <Input.Password id="studio-invitation" autoComplete="off" value={invite} onChange={(e) => setInvite(e.target.value)} maxLength={128} required />
                        {error && <Alert type="error" title={error} role="alert" />}
                        <Button type="primary" size="large" htmlType="submit" loading={busy} disabled={!invite.trim()}>
                            进入工作台 <ArrowRight size={16} />
                        </Button>
                    </form>
                </section>
            </main>
        </ConfigProvider>
    );
}
createRoot(document.getElementById("root")!).render(<Invitation />);
