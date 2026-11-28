import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Input, Modal, Select } from "antd";
import { Star } from "lucide-react";
import { studio, type Recipe } from "@/services/api/studio";

export function RecipesDialog({ rows, scope, current, onSelect, onClose }: { rows: Recipe[]; scope: string; current: string; onSelect: (id: string) => void; onClose: () => void }) {
    const cache = useQueryClient();
    const [search, setSearch] = useState("");
    const [filter, setFilter] = useState("全部");
    const [add, setAdd] = useState(false);
    const [name, setName] = useState("");
    const [steps, setSteps] = useState("");
    const [triggers, setTriggers] = useState("");
    const [description, setDescription] = useState("");
    const [category, setCategory] = useState("通用技能");
    const categories = Array.from(new Set(rows.map((r) => r.category)));
    const update = useMutation({
        mutationFn: async (row?: Recipe) => (row ? studio.favorite(row.id, !row.isFavorite) : studio.createRecipe({ name, steps: steps.split("\n"), category, description, triggers })),
        onSuccess: (_, row) => {
            void cache.invalidateQueries({ queryKey: ["studio", scope, "recipes"] });
            if (!row) {
                setAdd(false);
                setFilter("自建");
            }
        },
    });
    const visible = rows.filter((r) => (filter === "全部" || (filter === "收藏" && r.isFavorite) || (filter === "自建" && r.isCustom) || r.category === filter) && (r.name + r.description).toLowerCase().includes(search.trim().toLowerCase()));
    return (
        <Modal open title="导演技能库" footer={null} width={640} onCancel={onClose}>
            <div className="studio-modal studio-stack">
                <div className="studio-actions">
                    <Input aria-label="搜索导演技能" placeholder="搜索技能名称或用途" style={{ flex: "1 1 180px" }} value={search} onChange={(e) => setSearch(e.target.value)} />
                    <Select aria-label="技能分类" value={filter} onChange={setFilter} options={["全部", "收藏", "自建", ...categories].map((value) => ({ value, label: value }))} />
                    <Button onClick={() => setAdd((v) => !v)}>{add ? "收起表单" : "新建技能"}</Button>
                </div>
                {update.error && <Alert title={update.error.message} type="error" />}
                {add && (
                    <form
                        className="studio-panel studio-stack"
                        onSubmit={(e) => {
                            e.preventDefault();
                            update.mutate(undefined);
                        }}
                    >
                        <label>
                            技能名称
                            <Input required maxLength={70} value={name} onChange={(e) => setName(e.target.value)} />
                        </label>
                        <label>
                            分类
                            <Select value={category} onChange={setCategory} options={categories.map((value) => ({ value, label: value }))} />
                        </label>
                        <label>
                            用途
                            <Input maxLength={220} value={description} onChange={(e) => setDescription(e.target.value)} />
                        </label>
                        <label>
                            自动匹配词
                            <Input placeholder="例如：同城配送，批次核对" value={triggers} onChange={(e) => setTriggers(e.target.value)} />
                        </label>
                        <label>
                            工作步骤
                            <Input.TextArea required rows={3} placeholder="每行一个步骤" value={steps} onChange={(e) => setSteps(e.target.value)} />
                        </label>
                        <Button htmlType="submit" disabled={!name.trim() || !steps.trim()} loading={update.isPending}>
                            保存技能
                        </Button>
                    </form>
                )}
                {visible.map((r) => (
                    <article className="studio-panel studio-stack" key={r.id}>
                        <div className="studio-row">
                            <h3>{r.name}</h3>
                            <div className="studio-actions">
                                <Button type="text" aria-label={(r.isFavorite ? "取消收藏" : "收藏") + r.name} disabled={update.isPending} icon={<Star size={16} fill={r.isFavorite ? "currentColor" : "none"} />} onClick={() => update.mutate(r)} />
                                <Button onClick={() => onSelect(r.id)}>{current === r.id ? "已选用" : "选用"}</Button>
                            </div>
                        </div>
                        <p className="studio-copy">{r.description}</p>
                        <details>
                            <summary>工作步骤</summary>
                            <ol>
                                {r.steps.map((s, i) => (
                                    <li key={i}>{s}</li>
                                ))}
                            </ol>
                        </details>
                    </article>
                ))}
                {!visible.length && <p>没有匹配的技能。</p>}
            </div>
        </Modal>
    );
}
