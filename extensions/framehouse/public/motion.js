const palettes = {
  orbit: {
    name: "环形信号",
    bg: "#111a18",
    ink: "#e1ff9d",
    line: "#93c8a2",
    mute: "#76917a",
  },
  ember: {
    name: "赤陶日蚀",
    bg: "#30160f",
    ink: "#ffd4a9",
    line: "#fa8d49",
    mute: "#9d5132",
  },
  chalk: {
    name: "靛蓝坐标",
    bg: "#101e39",
    ink: "#f0f0e7",
    line: "#83aee9",
    mute: "#6a83ae",
  },
};
const sizes = {
  "16:9": [1280, 720],
  "9:16": [720, 1280],
  "1:1": [960, 960],
  "2.39:1": [1280, 536],
  "2.35:1": [1280, 544],
  "4:3": [960, 720],
};
const escape = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
function layer(w, h) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}
function lines(ctx, str, width, limit) {
  let row = "",
    out = [];
  for (const ch of Array.from(str || "")) {
    if (ch === "\n" || (row && ctx.measureText(row + ch).width > width)) {
      out.push(row);
      row = "";
      if (out.length === limit) break;
    }
    if (ch !== "\n") row += ch;
  }
  if (row && out.length < limit) out.push(row);
  return out;
}
function artwork(p, shot, scheme, title, sub) {
  const [w, h] = sizes[p.ratio] || sizes["16:9"],
    pal = palettes[scheme] || palettes.orbit;
  const bg = layer(w, h),
    type = layer(w, h),
    b = bg.getContext("2d"),
    f = type.getContext("2d");
  const base = Math.min(w, h),
    left = w * 0.072,
    wide = w > h,
    cy = wide ? h * 0.44 : h * 0.3,
    cx = wide ? w * 0.81 : w * 0.61;
  b.fillStyle = pal.bg;
  b.fillRect(0, 0, w, h);
  const glow = b.createRadialGradient(
    cx,
    cy,
    base * 0.018,
    cx,
    cy,
    base * 0.91,
  );
  glow.addColorStop(0, pal.mute);
  glow.addColorStop(0.53, pal.bg);
  glow.addColorStop(1, pal.bg);
  b.fillStyle = glow;
  b.fillRect(0, 0, w, h);
  b.save();
  b.translate(cx, cy);
  b.rotate(scheme === "chalk" ? -0.29 : -0.43);
  for (let i = 0; i < 42; i++) {
    const r = base * (0.18 + i * 0.0085);
    b.beginPath();
    b.ellipse(
      i * base * 0.003,
      -i * base * 0.001,
      r,
      r * (scheme === "ember" ? 0.68 : 0.52),
      0,
      0,
      Math.PI * 2,
    );
    b.strokeStyle = pal.line;
    b.globalAlpha = 0.19 + Math.sin((i / 41) * Math.PI) * 0.55;
    b.lineWidth = ((i % 6 === 0 ? 2 : 1) * base) / 640;
    b.stroke();
  }
  b.restore();
  b.globalAlpha = 0.23;
  b.fillStyle = pal.line;
  for (let x = left; x < w; x += base * 0.036)
    for (let y = h * 0.08; y < h * 0.94; y += base * 0.036)
      b.fillRect(x, y, 1.3, 1.3);
  b.globalAlpha = 1;
  const y = wide ? h * 0.51 : h * 0.57;
  f.fillStyle = pal.ink;
  f.font = `500 ${Math.round(base * 0.024)}px ui-monospace, monospace`;
  f.fillText(
    "FRAMEHOUSE   /   " +
      String(p.shots.findIndex((s) => s.id === shot.id) + 1).padStart(2, "0"),
    left,
    h * 0.115,
  );
  f.fillRect(left, y - base * 0.112, base * 0.078, Math.max(2, base * 0.005));
  const head = Math.round(base * (wide ? 0.104 : 0.101));
  f.font = `650 ${head}px "PingFang SC", "Microsoft YaHei", sans-serif`;
  const titles = lines(f, title, w * (wide ? 0.68 : 0.86), 2);
  titles.forEach((line, i) => f.fillText(line, left, y + i * head * 1.15));
  const start = y + (titles.length - 1) * head * 1.15 + base * 0.088,
    small = Math.round(base * 0.032);
  f.font = `400 ${small}px "PingFang SC", "Microsoft YaHei", sans-serif`;
  f.fillStyle = "#f1f0e5";
  lines(f, sub, w * 0.72, 2).forEach((line, i) =>
    f.fillText(line, left, start + i * small * 1.45),
  );
  f.fillStyle = pal.ink;
  f.globalAlpha = 0.7;
  f.font = `500 ${Math.round(base * 0.02)}px ui-monospace, monospace`;
  f.fillText(p.title.slice(0, 38), left, h * 0.91);
  const len = base * 0.048;
  f.strokeStyle = pal.ink;
  f.lineWidth = 1.5;
  f.beginPath();
  f.moveTo(w - left - len, h * 0.9);
  f.lineTo(w - left, h * 0.9);
  f.lineTo(w - left, h * 0.9 - len);
  f.stroke();
  return [bg, type];
}
export function makeTitleCard(project, shotId, api) {
  const shot = project.shots.find((s) => s.id === shotId);
  if (!shot) return Promise.reject(Error("请选择已有镜头。"));
  const d = document.createElement("dialog");
  d.className = "title-maker";
  d.setAttribute("aria-label", "制作动态字卡");
  d.innerHTML = `<div class="modal-head"><h2>制作动态字卡</h2><button type="button" class="icon-btn" data-cancel aria-label="关闭">×</button></div><form class="modal-body form"><canvas aria-label="字卡预览"></canvas><label>样式<select name="scheme">${Object.entries(
    palettes,
  )
    .map(([id, p]) => `<option value="${id}">${p.name}</option>`)
    .join(
      "",
    )}</select></label><label>主标题<input name="title" value="${escape(shot.title)}" maxlength="60" required></label><label>副标题<input name="sub" value="${escape(shot.voiceover || shot.description || "")}" maxlength="130"></label><p class="caption">本机渲染 · ${escape(project.ratio)} · ${Math.min(30, shot.duration)} 秒 · 24 fps。完成后绑定到当前镜头。</p><p class="error-line" role="alert"></p><div class="modal-actions"><button type="button" data-cancel class="soft">取消</button><button type="submit" class="primary">生成并绑定</button></div></form>`;
  document.body.appendChild(d);
  d.showModal();
  const form = d.querySelector("form"),
    canvas = form.querySelector("canvas");
  let layers,
    busy = false;
  function draw() {
    layers = artwork(
      project,
      shot,
      form.elements.scheme.value,
      form.elements.title.value,
      form.elements.sub.value,
    );
    canvas.width = layers[0].width;
    canvas.height = layers[0].height;
    const ctx = canvas.getContext("2d");
    layers.forEach((l) => ctx.drawImage(l, 0, 0));
  }
  draw();
  form.addEventListener("input", draw);
  return new Promise((resolve) => {
    function end(v) {
      d.close();
      d.remove();
      resolve(v);
    }
    d.querySelectorAll("[data-cancel]").forEach(
      (b) =>
        (b.onclick = () => {
          if (!busy) end(null);
        }),
    );
    d.addEventListener("cancel", (e) => {
      e.preventDefault();
      if (!busy) end(null);
    });
    form.onsubmit = async (e) => {
      e.preventDefault();
      if (busy) return;
      busy = true;
      form.inert = true;
      const submit = form.querySelector("[type=submit]");
      submit.textContent = "正在渲染…";
      try {
        const out = await api(
          "/api/projects/" +
            encodeURIComponent(project.id) +
            "/shots/" +
            encodeURIComponent(shotId) +
            "/title-card",
          {
            method: "POST",
            body: {
              revision: project.revision,
              background: layers[0].toDataURL("image/png"),
              typeLayer: layers[1].toDataURL("image/png"),
            },
          },
        );
        end(out);
      } catch (error) {
        form.querySelector(".error-line").textContent = error.message;
        busy = false;
        form.inert = false;
        submit.textContent = "生成并绑定";
      }
    };
  });
}
