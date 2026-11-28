import { useState } from "react";
import { Link } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, Button, Select } from "antd";
import { ArrowUp, SlidersHorizontal } from "lucide-react";
import { modelsFrom, studio, type Provider, type CloudRun } from "@/services/api/studio";
import { useUserStore } from "@/stores/use-user-store";
import { RunComposer } from "./shared-models-page";
import "./studio.css";

const names = { libtv: "LibTV", relay: "名创 AI" };
function useAccounts() {
    const scope = useUserStore((s) => s.user?.id) || "";
    return useQuery({ queryKey: ["studio", scope, "accounts"], queryFn: ({ signal }) => studio.accounts(signal), enabled: !!scope, staleTime: 60_000, retry: false });
}
export function SharedBalances({ compact = false }: { compact?: boolean }) {
    const query = useAccounts();
    const d = query.data;
    const lib = d?.libtv.value,
        relay = d?.relay.value;
    if (compact) return <strong title={"LibTV 官网快照 · 名创可用积分"}>{d ? "LibTV " + (lib?.balance ?? "—") + " · 名创 " + (relay?.balance ?? "—") : "共享积分"}</strong>;
    return (
        <section className="space-credit-home" aria-label="工作室共享积分">
            <header>
                <h2>工作室共享积分</h2>
                <Link to="/shared-models">账户与使用记录 ↗</Link>
            </header>
            <div className="shared-balances">
                <span>
                    LibTV　<strong>{lib?.balance ?? "—"}</strong> 积分　<small>{lib?.observedAt ? "官网快照 · " + new Date(lib.observedAt).toLocaleString("zh-CN") : "待核对余额"}</small>
                </span>
                <span>
                    名创 AI　<strong>{relay?.balance ?? "—"}</strong> 积分　<small>{d?.relay.stale ? "最近成功记录" : "可用额度"}</small>
                </span>
                <Button size="small" type="text" loading={query.isFetching} onClick={() => void query.refetch()}>
                    刷新
                </Button>
            </div>
            {query.error && <Alert type="warning" title={query.error.message} />}
        </section>
    );
}
type Target = { source: Provider; id: string; name: string; kind: string };
export function SharedComposer({ mode, prompt, onPrompt, native, onSession }: { mode: string; prompt: string; onPrompt: (v: string) => void; native: () => void; onSession: (id: string) => void }) {
    const scope = useUserStore((s) => s.user?.id) || "";
    const query = useAccounts();
    const candidates: Target[] = modelsFrom(query.data).filter((m) => m.ready && (mode === "text" ? m.source === "relay" && m.kind === "chat" : m.kind === mode));
    if (mode === "text" && query.data?.libtv.value) candidates.unshift({ id: "", source: "libtv", name: "LibTV 文字 Agent", kind: "agent" });
    const [selection, select] = useState("");
    const key = (m: Target) => m.source + "/" + m.id;
    const model = candidates.find((m) => key(m) === selection) ?? candidates[0];
    const [target, setTarget] = useState<Target | null>(null);
    const [result, setResult] = useState<CloudRun | null>(null);
    const start = useMutation({ mutationFn: (m: Target) => studio.create(prompt, "relay:" + m.id, "auto"), onSuccess: (s) => onSession(s.id) });
    const confirm = () => {
        if (!model || !prompt.trim()) return;
        if (model.kind === "chat") start.mutate(model);
        else setTarget(model);
    };
    return (
        <div className="shared-home">
            <textarea aria-label="共享创作需求" placeholder="输入你的镜头、画面或故事…" value={prompt} maxLength={60000} onChange={(e) => onPrompt(e.target.value)} />
            <div className="studio-row">
                <div className="studio-actions">
                    <Select
                        aria-label="选择共享模型"
                        showSearch={{ optionFilterProp: "label" }}
                        value={model ? key(model) : undefined}
                        placeholder={query.isFetching ? "正在读取模型…" : "暂无可用共享模型"}
                        loading={query.isFetching}
                        onChange={select}
                        options={Object.entries(names)
                            .map(([source, name]) => ({ label: name, options: candidates.filter((m) => m.source === source).map((m) => ({ label: name + " · " + m.name, value: key(m) })) }))
                            .filter((g) => g.options.length)}
                    />
                    <Button type="text" icon={<SlidersHorizontal size={15} />} onClick={native}>
                        站内模型与参考素材
                    </Button>
                </div>
                <Button type="primary" icon={<ArrowUp size={16} />} disabled={!model || !prompt.trim()} loading={start.isPending} onClick={confirm}>
                    {model?.kind === "chat" ? "进入导演对话" : "设置并确认"}
                </Button>
            </div>
            {query.error && <Alert type="warning" title={query.error.message} action={<Button onClick={() => void query.refetch()}>重试</Button>} />}
            {start.error && <Alert type="error" title={start.error.message} />}
            {target && (
                <RunComposer
                    target={target}
                    scope={scope}
                    initialPrompt={prompt}
                    onClose={() => setTarget(null)}
                    onSubmitted={(r) => {
                        setResult(r);
                        setTarget(null);
                    }}
                />
            )}
            {result && (
                <div role="status">
                    {result.state}　<Link to="/shared-models?tab=runs">查看提交记录</Link>
                </div>
            )}
        </div>
    );
}
