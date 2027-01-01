// Plays the server's part in the public demo: one recorded sample run, nothing is sent anywhere.
(() => {
  const real = window.fetch.bind(window), get = () => real("./demo.json").then(r => r.json()), data = get().catch(() => new Promise(r => setTimeout(r, 1500)).then(get)), runs = {};
  let outbox = [], count = 0;
  const copy = x => JSON.parse(JSON.stringify(x)), now = () => Date.now() / 1000;
  const no = text => { throw Object.assign(new Error(text), {status:409}); };

  async function answer(path, body) {
    const d = await data, parts = path.split("/").slice(2);
    if (parts[0] === "status") return {brains:{demo:true}, default:"demo", latest:null, online:false, team:d.team};
    if (parts[0] === "library") return [];
    if (parts[0] === "accounts") return body ? no("Accounts cannot be connected in the demo.") : Object.fromEntries(["claude", "youtube", "instagram", "fal", "claude-api"].map(k => [k, {state:"off", note:""}]));
    if (parts[0] === "outbox") {
      if (!body) return copy(outbox);
      const i = outbox.find(x => x.id === parts[1]) || no("Not found.");
      if (i.state !== "waiting") no("This was already answered.");
      if (body.approve && !body.text?.trim()) no("The text is empty.");
      if (body.approve) { i.text = body.text.trim(); if (body.title?.trim()) i.extra.title = body.title.trim(); }
      return copy(Object.assign(i, body.approve ? {state:"sent", note:"Demo: nothing was really posted."} : {state:"dismissed"}));
    }
    if (parts[0] === "runs" && parts.length === 1) { const id = "demo" + ++count; runs[id] = {task:body.task, stop:null}; return {id}; }
    if (parts[2] === "stop") { runs[parts[1]]?.stop?.(); return {ok:true}; }
    no("This does not work in the demo.");
  }
  window.fetch = async (path, options = {}) => {
    if (typeof path !== "string" || !path.startsWith("/api/")) return real(path, options);
    const reply = (x, status) => new Response(JSON.stringify(x), {status, headers:{"Content-Type":"application/json"}});
    try { return reply(await answer(path, options.body ? JSON.parse(options.body) : null), 200); } catch (e) { return reply({detail:e.message}, e.status || 500); }
  };

  window.EventSource = class {
    constructor(path) {
      const id = path.split("/")[3], mine = runs[id]; this.timers = [];
      data.then(d => {
        const start = now(); let last = null;
        const send = snap => { last = snap; this.onmessage?.({data:JSON.stringify(snap)}); };
        const fix = t => t == null ? t : t + start; // recorded times count from the start of the run
        d.frames.forEach(f => this.timers.push(setTimeout(() => {
          const s = copy(f.snap); Object.assign(s, {id, task:mine.task, created:start}); s.nodes.forEach(n => { n.started = fix(n.started); n.ended = fix(n.ended); });
          f.outbox.forEach(i => outbox.unshift({...copy(i), id:id + i.id, created:now()})); send(s);
        }, f.at * 1000)));
        mine.stop = () => { this.close(); if (last?.state !== "running") return; last.state = "stopped"; last.nodes.forEach(n => { if (["waiting", "working", "asking"].includes(n.status)) Object.assign(n, {status:"stopped", ended:now()}); }); send(last); };
      });
    }
    close() { this.timers.forEach(clearTimeout); this.timers = []; }
  };
  addEventListener("DOMContentLoaded", () => { document.getElementById("task").value = "Make a 30 second reel about my AI agent team, with a cover, and prepare it for Instagram and YouTube."; });
})();
