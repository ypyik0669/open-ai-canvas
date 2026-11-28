import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Drawer, Input, Progress, Select, Spin, Tabs } from "antd";
import { ArrowRight, FileArchive, History, LayoutDashboard, Plus, Send, SlidersHorizontal } from "lucide-react";
import { PageHeader, WorkspacePage } from "@/components/layout/workspace-page";
import { modelsFrom, studio, type DirectorSession, type DirectionPlan, type TextPacket } from "@/services/api/studio";
import { useUserStore } from "@/stores/use-user-store";
import { RecipesDialog } from "./recipes-dialog";
import "./studio.css";

function readDraft(key: string) {
    try {
        return sessionStorage.getItem(key) || "";
    } catch {
        return "";
    }
}
function storeDraft(key: string, value: string) {
    try {
        if (value) sessionStorage.setItem(key, value);
        else sessionStorage.removeItem(key);
    } catch {
        /* The input remains available when tab storage is full. */
    }
}
function pending(status?: string) {
    return status === "queued" || status === "running";
}
function sourceName(turn: number | null) {
    return turn === null ? "手动选择" : turn === 0 ? "初始简报" : `第 ${turn} 次补充`;
}
function WorkOrder({ plan, onSource }: { plan: DirectionPlan; onSource: (turn: number) => void }) {
    const evidence = (row: { source: string; turn: number | null }) => (
        <details>
            <summary>{sourceName(row.turn)}</summary>
            <p className="studio-copy">{row.source}</p>
            {row.turn !== null && (
                <Button size="small" type="link" onClick={() => onSource(row.turn!)}>
                    定位原话
                </Button>
            )}
        </details>
    );
    return (
        <aside className="studio-panel studio-stack" id="director-work-order" tabIndex={-1} aria-label="会话工作单">
            <div className="studio-row">
                <h2>会话工作单</h2>
                <small>{plan.turnCount} 次补充</small>
            </div>
            <section>
                <h3>当前要求</h3>
                {plan.requirements.map((r) => (
                    <div className="studio-plan-row" key={r.label}>
                        <div className="studio-row">
                            <small>{r.label}</small>
                            <strong>{r.value}</strong>
                        </div>
                        {r.previous && <small>前一版 · {r.previous}</small>}
                        {evidence(r)}
                    </div>
                ))}
                {!plan.requirements.length && <p className="studio-muted">针对片长、画幅等规格的要求会出现在这里。</p>}
            </section>
            <section>
                <h3>{plan.mode === "auto" ? "自动搭配的技能" : "手动指定的技能"}</h3>
                {plan.skills.map((s) => (
                    <div className="studio-plan-row" key={s.id}>
                        <strong>{s.name}</strong>
                        {evidence(s)}
                    </div>
                ))}
                {!plan.skills.length && <p className="studio-muted">还没有匹配到技能，可以补充题材或从技能库选择。</p>}
            </section>
        </aside>
    );
}

function Packet({ packet }: { packet: TextPacket }) {
    const text = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v, null, 2));
    return (
        <div className="studio-stack">
            {(packet.sections || []).map((s, i) => (
                <details key={i}>
                    <summary>
                        {i + 1} · {s.title}
                    </summary>
                    <p className="studio-copy">{text(s.body ?? s.content ?? s.text ?? s.markdown)}</p>
                </details>
            ))}
            {!!packet.shots?.length && (
                <details>
                    <summary>逐镜头资料 · {packet.shots.length} 镜</summary>
                    {packet.shots.map((shot, i) => (
                        <details key={i}>
                            <summary>
                                镜头 {i + 1} · {String(shot.title || shot.action || "").slice(0, 36)}
                            </summary>
                            <dl>
                                {Object.entries(shot).map(([k, v]) => (
                                    <div key={k}>
                                        <dt>{k}</dt>
                                        <dd className="studio-copy">{text(v)}</dd>
                                    </div>
                                ))}
                            </dl>
                        </details>
                    ))}
                </details>
            )}
            {!!packet.facts?.length && (
                <details>
                    <summary>待确认的事实</summary>
                    {packet.facts.map((s, i) => (
                        <p key={i} className="studio-copy">
                            {text(s)}
                        </p>
                    ))}
                </details>
            )}
        </div>
    );
}
export default function BriefDirectorPage() {
    const { sessionId = "" } = useParams();
    const scope = useUserStore((s) => s.user?.id) || "";
    const [params] = useSearchParams();
    return <DirectorWorkspace key={JSON.stringify([scope, sessionId, params.get("model")])} id={sessionId} scope={scope} model={params.get("model") || ""} />;
}
export function FloatingDirector({ open, close, canvasAgent }: { open: boolean; close: () => void; canvasAgent: () => void }) {
    const scope = useUserStore((s) => s.user?.id) || "";
    const key = "studio.floating-director." + scope;
    const [id, setId] = useState(() => readDraft(key));
    const select = (next: string) => {
        storeDraft(key, next);
        setId(next);
    };
    return (
        <Drawer title="创作 Agent" open={open} onClose={close} size="min(680px, 100vw)" classNames={{ body: "director-drawer-body" }} extra={<Button onClick={canvasAgent}>画布 Agent</Button>}>
            <DirectorWorkspace key={id} id={id} scope={scope} model="" onSelect={select} onCanvas={close} />
        </Drawer>
    );
}
export function HomeDirector() {
    const scope = useUserStore((s) => s.user?.id) || "";
    const key = "studio.floating-director." + scope;
    const [id, setId] = useState(() => readDraft(key));
    return (
        <DirectorWorkspace
            key={id}
            id={id}
            scope={scope}
            model=""
            onSelect={(next) => {
                storeDraft(key, next);
                setId(next);
            }}
        />
    );
}
function DirectorWorkspace({ id, scope, model, onSelect, onCanvas }: { id: string; scope: string; model: string; onSelect?: (id: string) => void; onCanvas?: () => void }) {
    const cache = useQueryClient(),
        navigate = useNavigate();
    const selectSession = (next: string) => (onSelect ? onSelect(next) : navigate(next ? "/director/" + next : "/director"));
    const { modal } = App.useApp();
    const key = ["studio", scope],
        draftKey = "studio.director." + scope + "." + (id || "new");
    const [draft, setDraft] = useState(() => readDraft(draftKey));
    const [manualEngine, setEngine] = useState(model ? "relay:" + model : "");
    const [chosenRecipe, setRecipe] = useState("");
    const [showRecipes, setShowRecipes] = useState(false);
    const [tab, setTab] = useState("discussion");
    const thread = useRef<HTMLDivElement>(null),
        alive = useRef(true);
    useEffect(() => {
        alive.current = true;
        return () => {
            alive.current = false;
        };
    }, []);
    const sessions = useQuery({ queryKey: [...key, "sessions"], queryFn: ({ signal }) => studio.sessions(signal) });
    const recipes = useQuery({ queryKey: [...key, "recipes"], queryFn: ({ signal }) => studio.recipes(signal) });
    const accounts = useQuery({ queryKey: [...key, "accounts"], queryFn: ({ signal }) => studio.accounts(signal), staleTime: 60_000 });
    const record = useQuery({ queryKey: [...key, "director", id], queryFn: ({ signal }) => studio.session(id, signal), enabled: !!id, refetchInterval: (q) => (pending(q.state.data?.status) || q.state.data?.conversationBusy ? 2000 : false) });
    const session = record.data,
        engine = manualEngine || session?.engine || "ondevice",
        recipe = chosenRecipe || session?.recipe || "auto";
    const job = useQuery({ queryKey: [...key, "job", session?.jobId], queryFn: ({ signal }) => studio.job(session!.jobId, signal), enabled: !!session?.jobId, refetchInterval: (q) => (pending(q.state.data?.status) ? 1500 : false) });
    const models = modelsFrom(accounts.data).filter((m) => m.source === "relay" && m.kind === "chat" && m.ready);
    const engines = [{ value: "ondevice", label: "本机导演" }, { value: "configured", label: "已配置模型" }, ...models.map((m) => ({ value: "relay:" + m.id, label: "名创 · " + m.name }))];
    if (engine.startsWith("relay:") && !engines.some((o) => o.value === engine)) engines.push({ value: engine, label: "名创 · " + engine.slice(6) });
    const save = (s: DirectorSession) => {
        cache.setQueryData([...key, "director", s.id], s);
        void cache.invalidateQueries({ queryKey: [...key, "sessions"] });
    };
    const send = useMutation({
        mutationFn: () => (id ? studio.reply(id, draft.trim(), engine, recipe) : studio.create(draft.trim(), engine, recipe)),
        onSuccess: (s) => {
            save(s);
            storeDraft(draftKey, "");
            if (alive.current) {
                setDraft("");
                if (!id) selectSession(s.id);
            }
        },
    });
    const choose = useMutation({
        mutationFn: (next: string) => studio.changeRecipe(id, next),
        onSuccess: (s) => {
            save(s);
            if (alive.current) setShowRecipes(false);
        },
    });
    const publish = useMutation({
        mutationFn: () => studio.canvas(id),
        onSuccess: ({ url }) => {
            if (alive.current && /^\/canvas\/[\w-]+$/.test(url)) {
                onCanvas?.();
                navigate(url);
            }
        },
    });
    const produce = useMutation({
        mutationFn: () => studio.produce(id, engine, recipe, ""),
        onSuccess: (j) => {
            cache.setQueryData([...key, "job", j.id], j);
            void cache.invalidateQueries({ queryKey: [...key, "director", id] });
        },
    });
    const download = useMutation({
        mutationFn: () => studio.download(id),
        onSuccess: (blob) => {
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = (session?.title || "导演") + " · 文字制作包.zip";
            link.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        },
    });
    const busy = send.isPending || choose.isPending || produce.isPending || !!session?.conversationBusy || pending(session?.status);
    const limit = id ? 20000 : 60000;
    const error = send.error || choose.error || publish.error || produce.error || download.error;
    const changeDraft = (v: string) => {
        setDraft(v);
        storeDraft(draftKey, v);
    };
    const submit = () => {
        if (!busy && draft.trim() && (!id || session)) send.mutate();
    };
    useEffect(() => {
        if (thread.current) thread.current.scrollTop = thread.current.scrollHeight;
    }, [session?.messages.length, tab]);
    const onSource = (turn: number) => {
        setTab("discussion");
        requestAnimationFrame(() => {
            const el = thread.current?.querySelector<HTMLElement>('[data-director-turn="' + turn + '"]');
            el?.scrollIntoView({ block: "nearest" });
            el?.focus({ preventScroll: true });
        });
    };
    const history = sessions.data || [];
    const recent = (
        <section className="studio-panel studio-stack">
            <div className="studio-row">
                <h2>工作室会话</h2>
                <History size={16} />
            </div>
            {sessions.isLoading ? (
                <Spin />
            ) : sessions.error ? (
                <Alert title={sessions.error.message} type="error" />
            ) : history.length ? (
                history.slice(0, 12).map((s) => (
                    <button type="button" className="studio-history-link" onClick={() => selectSession(s.id)} key={s.id}>
                        <span>{s.title}</span>
                        <ArrowRight size={14} />
                    </button>
                ))
            ) : (
                <p className="studio-muted">第一份简报会保存在这里。</p>
            )}
        </section>
    );
    return (
        <WorkspacePage className={"studio-page director-space " + (session ? "has-session" : "new-session")}>
            <PageHeader
                title={session ? "导演对话" : "和导演聊聊你的创作"}
                description={session?.title || "贴入完整简报，随时补充或修改制作要求。"}
                actions={
                    <div className="studio-actions">
                        {!!history.length && (
                            <Select
                                aria-label="切换工作室会话"
                                style={{ width: 185 }}
                                showSearch={{ optionFilterProp: "label" }}
                                value={id || undefined}
                                placeholder="打开已有会话"
                                onChange={selectSession}
                                options={history.map((s) => ({ value: s.id, label: s.title }))}
                            />
                        )}{" "}
                        {id && (
                            <Button icon={<Plus size={15} />} onClick={() => selectSession("")}>
                                新会话
                            </Button>
                        )}
                    </div>
                }
            />
            {record.error ? (
                <Alert title={record.error.message} type="error" action={<Button onClick={() => void record.refetch()}>重试</Button>} />
            ) : id && !session ? (
                <Spin />
            ) : (
                <div className="studio-split">
                    <div className="studio-stack">
                        <section className="studio-panel studio-stack">
                            {session ? (
                                <Tabs
                                    tabBarExtraContent={
                                        <Button
                                            className="studio-plan-shortcut"
                                            size="small"
                                            onClick={() => {
                                                const panel = document.getElementById("director-work-order");
                                                panel?.scrollIntoView({ block: "start" });
                                                panel?.focus({ preventScroll: true });
                                            }}
                                        >
                                            查看工作单
                                        </Button>
                                    }
                                    activeKey={tab}
                                    onChange={setTab}
                                    items={[
                                        { key: "discussion", label: "导演对话" },
                                        { key: "packet", label: "文字制作包" },
                                    ]}
                                />
                            ) : (
                                <h2 className="sr-only">新的创作简报</h2>
                            )}
                            {session && tab === "discussion" && (
                                <div className="studio-thread" role="log" aria-label="导演对话记录" ref={thread}>
                                    {session.messages.map((m, i) => (
                                        <article className="studio-message" data-role={m.role} key={i} data-director-turn={m.role === "user" ? Math.floor(i / 2) : undefined} tabIndex={-1}>
                                            <small>{m.role === "user" ? "需求" : "导演"}</small>
                                            {m.text.length > 1400 ? (
                                                <details>
                                                    <summary>{m.text.slice(0, 76)}…　展开全文</summary>
                                                    <p className="studio-copy">{m.text}</p>
                                                </details>
                                            ) : (
                                                <p className="studio-copy">{m.text}</p>
                                            )}
                                        </article>
                                    ))}
                                </div>
                            )}
                            {tab === "discussion" && (
                                <form
                                    className="studio-stack"
                                    onSubmit={(e) => {
                                        e.preventDefault();
                                        submit();
                                    }}
                                >
                                    <Input.TextArea
                                        aria-label={id ? "补充或修改要求" : "完整创作简报"}
                                        placeholder={id ? "告诉导演要改什么，或询问当前要求…" : "粘贴创作需求，或从一句想法开始…"}
                                        value={draft}
                                        onChange={(e) => changeDraft(e.target.value)}
                                        onKeyDown={(e) => {
                                            if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && !e.nativeEvent.isComposing) {
                                                e.preventDefault();
                                                submit();
                                            }
                                        }}
                                        maxLength={limit}
                                        autoSize={{ minRows: id ? 3 : 4, maxRows: 15 }}
                                        readOnly={send.isPending}
                                        showCount
                                    />
                                    <div className="studio-row">
                                        <div className="studio-actions">
                                            <Select aria-label="导演模型" style={{ width: 165 }} showSearch={{ optionFilterProp: "label" }} value={engine} options={engines} onChange={setEngine} disabled={busy} />
                                            <Button icon={<SlidersHorizontal size={14} />} onClick={() => setShowRecipes(true)} disabled={busy || !recipes.data}>
                                                {recipes.data?.find((r) => r.id === recipe)?.name || "自动搭配技能"}
                                            </Button>
                                        </div>
                                        <Button type="primary" htmlType="submit" icon={<Send size={15} />} loading={send.isPending} disabled={busy || !draft.trim()}>
                                            {id ? "发送修改" : "开始导演对话"}
                                        </Button>
                                    </div>
                                    {engine.startsWith("relay:") && <small>名创模型的文字调用使用工作室共享额度。</small>}
                                </form>
                            )}
                            {tab === "packet" && session && (session.production ? <Packet packet={session.production} /> : <p className="studio-copy">确认工作单后，可整理剧本、分镜、提示词和待核事实。</p>)}
                            {error && <Alert type="error" title={error.message} role="alert" />}
                            {recipes.error && <Alert type="warning" title={recipes.error.message} action={<Button onClick={() => void recipes.refetch()}>重试技能库</Button>} />}
                            {session && (
                                <div className="studio-actions">
                                    <Button icon={<LayoutDashboard size={15} />} onClick={() => publish.mutate()} loading={publish.isPending} disabled={busy}>
                                        送入画布
                                    </Button>
                                    {tab === "packet" && (
                                        <>
                                            <Button
                                                disabled={busy}
                                                onClick={() =>
                                                    modal.confirm({
                                                        title: session.production ? "按当前工作单重新整理文字包？" : "按当前工作单整理文字包？",
                                                        content: engine.startsWith("relay:") ? "文字调用由名创共享账户按用量结算。" : "本次只整理文字资料。",
                                                        okText: "整理文字包",
                                                        cancelText: "取消",
                                                        onOk: () => produce.mutate(),
                                                    })
                                                }
                                            >
                                                整理文字包
                                            </Button>
                                            {session.production && (
                                                <Button icon={<FileArchive size={15} />} loading={download.isPending} onClick={() => download.mutate()}>
                                                    导出文字包
                                                </Button>
                                            )}
                                        </>
                                    )}
                                </div>
                            )}
                            {job.data && (
                                <div role="status">
                                    <small>{job.data.detail}</small>
                                    {pending(job.data.status) && <Progress percent={job.data.progress} size="small" />}
                                    {job.data.error && <Alert type="error" title={job.data.error} />}
                                </div>
                            )}
                        </section>
                    </div>
                    {session ? (
                        <WorkOrder plan={session.plan} onSource={onSource} />
                    ) : (
                        <details className="director-history">
                            <summary>
                                <History size={15} /> 最近会话 · {history.length}
                            </summary>
                            {recent}
                        </details>
                    )}
                </div>
            )}
            {showRecipes && (
                <RecipesDialog
                    scope={scope}
                    rows={recipes.data || []}
                    current={recipe}
                    onClose={() => setShowRecipes(false)}
                    onSelect={(v) => {
                        if (id) {
                            choose.mutate(v);
                        } else {
                            setRecipe(v);
                            setShowRecipes(false);
                        }
                    }}
                />
            )}
        </WorkspacePage>
    );
}
