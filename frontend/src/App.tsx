import { useEffect, useMemo, useRef, useState } from "react";
const API = import.meta.env.VITE_JARVIS_API || "http://127.0.0.1:8765";
let ownerToken = sessionStorage.getItem("jarvis-owner-token") || "";
type Agent = {id:string;name:string;purpose:string;model_config?:{provider:string;model:string;base_url?:string;temperature:number}|null;model_routes?:Record<string,{provider:string;model:string;base_url?:string;temperature:number}>};
type Message = {role:string;content:string;provider?:string;model?:string;task_type?:string};
type Conversation = {id:string;title:string};
type PendingAction = {pending_id:string;tool_name:string;arguments:Record<string,unknown>;agent_id:string;created_at:number};
type AgentMessage = {id:string;sender:string;recipient:string;subject:string;body:string;proposed_time?:string|null;status:string;reply?:string|null;reply_time?:string|null;created_at:number};
type CouncilResult = {council:{id:string;phase:string};proposals:{agent_id:string;content:string}[];reviews:{reviewer_agent:string;content:string}[];debates:{round_number:number;agent_id:string;content:string}[]};
type CouncilTask = {title:string;description:string;agent_id:string};
type CouncilAssignment = {id:string;title:string;description:string;assigned_agent:string;status:string;result?:{reply?:string;error?:string}|null};
type CouncilExecution = {council:{id:string;phase:string};assignments:CouncilAssignment[];decision?:{lead_agent:string;content:string}|null};
type AgentTask = {id:string;agent_id:string;title:string;instructions:string;status:string;created_at:number;updated_at:number;result?:{reply?:string}|null;error?:string|null};
const marks:Record<string,string>={jarvis:"J",friday:"F",karen:"K",ultron:"U",vision:"V",edith:"E"};
async function api<T>(path:string,init?:RequestInit):Promise<T>{
 const method=(init?.method||"GET").toUpperCase();let response:Response|undefined;let lastError:unknown;
 const attempts=method==="GET"?20:1;
 for(let attempt=0;attempt<attempts;attempt++){
  try{response=await fetch(API+path,{...init,headers:{"Content-Type":"application/json",...(ownerToken?{"X-Jarvis-Token":ownerToken}:{}),...(init?.headers||{})}});break;}
  catch(error){lastError=error;if(attempt+1<attempts)await new Promise(resolve=>setTimeout(resolve,500));}
 }
 if(!response)throw lastError instanceof Error?lastError:new Error("JARVIS API is not available");
 const body=await response.json().catch(()=>({detail:response.statusText}));
 if(!response.ok)throw new Error(body.detail||body.error||"Request failed");
 return body as T;
}
export default function App(){
 const [agents,setAgents]=useState<Agent[]>([]),[active,setActive]=useState("jarvis");
 const [visualMode,setVisualMode]=useState<"cockpit"|"sharingan">(()=>localStorage.getItem("jarvis-visual-mode")==="sharingan"?"sharingan":"cockpit");
 const [guardianStopped,setGuardianStopped]=useState(false);
 const composerRef=useRef<HTMLTextAreaElement>(null);
 const [tab,setTab]=useState<"chat"|"council"|"tasks"|"inbox">("chat"),[conversation,setConversation]=useState<Conversation|null>(null);
 const [messages,setMessages]=useState<Message[]>([]),[draft,setDraft]=useState(""),[busy,setBusy]=useState(false);
 const [error,setError]=useState(""),[configOpen,setConfigOpen]=useState(false),[token,setToken]=useState(ownerToken);
 const [provider,setProvider]=useState("gemini"),[model,setModel]=useState("gemini-2.5-flash"),[baseUrl,setBaseUrl]=useState(""),[temperature,setTemperature]=useState("0.4"),[routeType,setRouteType]=useState("default");
 const [conversations,setConversations]=useState<Conversation[]>([]),[pendingActions,setPendingActions]=useState<PendingAction[]>([]),[inbox,setInbox]=useState<AgentMessage[]>([]),[rescheduleTimes,setRescheduleTimes]=useState<Record<string,string>>({});
 const [brief,setBrief]=useState(""),[participants,setParticipants]=useState<string[]>(["jarvis","friday","vision"]);
 const [agentTasks,setAgentTasks]=useState<AgentTask[]>([]),[independentTitle,setIndependentTitle]=useState(""),[independentInstructions,setIndependentInstructions]=useState("");
 const [councilResult,setCouncilResult]=useState<CouncilResult|null>(null),[councilId,setCouncilId]=useState(""),[taskDrafts,setTaskDrafts]=useState<CouncilTask[]>([]),[taskTitle,setTaskTitle]=useState(""),[taskDescription,setTaskDescription]=useState(""),[taskAgent,setTaskAgent]=useState("jarvis"),[assignmentsCreated,setAssignmentsCreated]=useState(false),[assignmentResult,setAssignmentResult]=useState<CouncilExecution|null>(null);
 const selected=agents.find(a=>a.id===active),configured=Boolean(selected?.model_config);
 const names=useMemo(()=>Object.fromEntries(agents.map(a=>[a.id,a.name])),[agents]);
 useEffect(()=>{api<Agent[]>("/agents").then(setAgents).catch(e=>setError(e.message));refreshPending();api<{stopped:boolean}>("/guardian/status").then(s=>setGuardianStopped(s.stopped)).catch(()=>{});},[]);
 useEffect(()=>{document.documentElement.dataset.visualMode=visualMode;localStorage.setItem("jarvis-visual-mode",visualMode);},[visualMode]);
 useEffect(()=>{const onKeyDown=(event:KeyboardEvent)=>{if(event.ctrlKey&&event.altKey&&event.key.toLowerCase()==="h"){event.preventDefault();setVisualMode(mode=>mode==="cockpit"?"sharingan":"cockpit");}if(event.ctrlKey&&event.altKey&&event.key==="End"){event.preventDefault();setError("");api<{stopped:boolean}>("/guardian/stop",{method:"POST"}).then(s=>setGuardianStopped(s.stopped)).catch(e=>setError(e.message));}};window.addEventListener("keydown",onKeyDown);return()=>window.removeEventListener("keydown",onKeyDown);},[]);
 useEffect(()=>{
  setConversation(null);setMessages([]);
  const a=agents.find(x=>x.id===active);
  setRouteType("default");
  if(a?.model_config){setProvider(a.model_config.provider);setModel(a.model_config.model);setBaseUrl(a.model_config.base_url||"");setTemperature(String(a.model_config.temperature));}
  else{setProvider("gemini");setModel("gemini-2.5-flash");setBaseUrl("");setTemperature("0.4");}
  api<Conversation[]>("/agents/"+active+"/conversations").then(setConversations).catch(()=>setConversations([]));
 },[active,agents.length]);
 useEffect(()=>{if(tab==="inbox"&&agents.length)loadInbox();},[tab,agents.length]);
 useEffect(()=>{if(tab!=="tasks")return;loadAgentTasks(active);const timer=window.setInterval(()=>loadAgentTasks(active),2500);return()=>window.clearInterval(timer);},[tab,active]);
 async function loadInbox(){try{const lists=await Promise.all(agents.map(a=>api<AgentMessage[]>("/agents/"+a.id+"/messages")));const unique=new Map<string,AgentMessage>();lists.flat().forEach(m=>unique.set(m.id,m));setInbox([...unique.values()].sort((a,b)=>b.created_at-a.created_at));}catch(e){setError((e as Error).message);}}
 async function loadAgentTasks(agentId:string){try{setAgentTasks(await api<AgentTask[]>("/agents/"+agentId+"/tasks"));}catch(e){setError((e as Error).message);}}
 async function createIndependentTask(){if(!independentTitle.trim()||!independentInstructions.trim())return;setBusy(true);setError("");try{await api<AgentTask>("/agents/"+active+"/tasks",{method:"POST",body:JSON.stringify({title:independentTitle,instructions:independentInstructions})});setIndependentTitle("");setIndependentInstructions("");await loadAgentTasks(active);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function resumeIndependentTask(taskId:string){setBusy(true);setError("");try{await api("/agent-tasks/"+taskId+"/resume",{method:"POST"});await loadAgentTasks(active);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function respondToInvite(m:AgentMessage,response:string){setBusy(true);setError("");try{await api("/agent-messages/"+m.id+"/respond",{method:"POST",body:JSON.stringify({agent_id:m.recipient,response,reply:response==="accept"?"Accepted.":response==="decline"?"Declined.":"Can we reschedule?",proposed_time:response==="reschedule"?rescheduleTimes[m.id]:null})});await loadInbox();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function refreshPending(){try{setPendingActions(await api<PendingAction[]>("/guardian/pending"));}catch{setPendingActions([]);}}
 async function toggleGuardian(){setError("");try{const state=await api<{stopped:boolean}>(guardianStopped?"/guardian/resume":"/guardian/stop",{method:"POST"});setGuardianStopped(state.stopped);}catch(e){setError((e as Error).message);}}
 async function approvePending(id:string){setBusy(true);setError("");try{const result=await api<{success:boolean;result?:unknown}>("/guardian/pending/"+id+"/approve",{method:"POST"});setMessages(old=>[...old,{role:"assistant",content:"Owner-approved action result: "+JSON.stringify(result.result??result)}]);await refreshPending();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function rejectPending(id:string){setBusy(true);setError("");try{await api("/guardian/pending/"+id+"/reject",{method:"POST"});setMessages(old=>[...old,{role:"assistant",content:"The requested action was rejected. No change was made."}]);await refreshPending();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function newConversation(){
  setError("");try{const c=await api<Conversation>("/agents/"+active+"/conversations",{method:"POST",body:JSON.stringify({title:"New conversation"})});setConversation(c);setMessages([]);setConversations(old=>[c,...old]);}catch(e){setError((e as Error).message);}
 }
 async function openConversation(c:Conversation){
  setError("");setConversation(c);try{setMessages(await api<Message[]>("/agents/"+active+"/conversations/"+c.id+"/messages"));}catch(e){setError((e as Error).message);}
 }
 async function send(){
  if(!draft.trim()||busy)return;if(!configured){setConfigOpen(true);setError("Configure a model for this agent before chatting.");return;}
  setBusy(true);setError("");const text=draft;setDraft("");
  try{
   let current=conversation;
   if(!current){current=await api<Conversation>("/agents/"+active+"/conversations",{method:"POST",body:JSON.stringify({title:text.slice(0,60)})});setConversation(current);setConversations(old=>[current!,...old]);}
   setMessages(old=>[...old,{role:"user",content:text}]);
   const result=await api<{reply:string;provider:string;model:string;task_type:string}>("/agents/"+active+"/conversations/"+current.id+"/messages",{method:"POST",body:JSON.stringify({content:text})});
   setMessages(old=>[...old,{role:"assistant",content:result.reply,provider:result.provider,model:result.model,task_type:result.task_type}]);await refreshPending();
  }catch(e){setError((e as Error).message);setDraft(text);}finally{setBusy(false);}
 }
 async function changeRoute(route:string){
  setRouteType(route);
  if(route==="default"){const config=agents.find(a=>a.id===active)?.model_config;if(config){setProvider(config.provider);setModel(config.model);setBaseUrl(config.base_url||"");setTemperature(String(config.temperature));}else{setProvider("gemini");setModel("gemini-2.5-flash");setBaseUrl("");setTemperature("0.4");}return;}
  try{const routes=await api<Record<string,{provider:string;model:string;base_url?:string;temperature:number}>>("/agents/"+active+"/models/routes");const config=routes[route];if(config){setProvider(config.provider);setModel(config.model);setBaseUrl(config.base_url||"");setTemperature(String(config.temperature));}else{setProvider("gemini");setModel("gemini-2.5-flash");setBaseUrl("");setTemperature("0.4");}}catch(e){setError((e as Error).message);}
 }
 async function saveModel(){
  setBusy(true);setError("");
  try{const endpoint=routeType==="default"?"/agents/"+active+"/model":"/agents/"+active+"/models/routes/"+routeType;const config=await api<{provider:string;model:string;base_url?:string;temperature:number}>(endpoint,{method:"PUT",body:JSON.stringify({provider,model,base_url:baseUrl||null,temperature:Number(temperature)})});setAgents(old=>old.map(a=>a.id===active?(routeType==="default"?{...a,model_config:config}:{...a,model_routes:{...(a.model_routes||{}),[routeType]:config}}):a));setConfigOpen(false);}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function startCouncil(){
  if(!brief.trim()||!participants.length)return;setBusy(true);setError("");setCouncilResult(null);setAssignmentResult(null);setTaskDrafts([]);setAssignmentsCreated(false);
  try{const c=await api<{id:string}>("/councils",{method:"POST",body:JSON.stringify({brief,participants})});setCouncilId(c.id);setTaskAgent(participants[0]);setCouncilResult(await api<CouncilResult>("/councils/"+c.id+"/run",{method:"POST"}));}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 function addCouncilTask(){if(!taskTitle.trim()||!taskDescription.trim()||!taskAgent)return;setTaskDrafts(old=>[...old,{title:taskTitle.trim(),description:taskDescription.trim(),agent_id:taskAgent}]);setTaskTitle("");setTaskDescription("");}
 async function retryCouncilTask(id:string){
  setBusy(true);setError("");
  try{await api("/councils/"+councilId+"/assignments/"+id+"/retry",{method:"POST"});const result=await api<CouncilExecution>("/councils/"+councilId+"/execute",{method:"POST"});setAssignmentResult(result);if(result.council.phase==="peer_review"){const final=await api<CouncilExecution>("/councils/"+councilId+"/finalize",{method:"POST"});setAssignmentResult(final);}}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function executeCouncil(){
  if(!councilId)return;setBusy(true);setError("");
  try{
   if(assignmentResult?.council.phase==="peer_review"){
    const final=await api<CouncilExecution>("/councils/"+councilId+"/finalize",{method:"POST"});setAssignmentResult(final);return;
   }
   if(!assignmentsCreated){
    if(!taskDrafts.length){setError("Add at least one task for the Council to execute.");return;}
    await api("/councils/"+councilId+"/assignments",{method:"POST",body:JSON.stringify({tasks:taskDrafts})});setAssignmentsCreated(true);
   }
   const result=await api<CouncilExecution>("/councils/"+councilId+"/execute",{method:"POST"});setAssignmentResult(result);
   if(result.council.phase==="peer_review"){const final=await api<CouncilExecution>("/councils/"+councilId+"/finalize",{method:"POST"});setAssignmentResult(final);}
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const toggle=(id:string)=>setParticipants(old=>old.includes(id)?old.filter(x=>x!==id):[...old,id]);
 return <div className={"shell "+(visualMode==="sharingan"?"sharingan-mode":"")}>
  <aside className="rail"><div className="brand-mark">◈</div><div className="rail-label">AGENTS</div>
   {agents.map(a=><button key={a.id} className={"agent-orb "+(active===a.id?"active":"")} title={a.name} onClick={()=>{setActive(a.id);setTab("chat");}}>{marks[a.id]||"•"}</button>)}
   <div className="rail-spacer"/><button className={"rail-action "+(tab==="council"?"active":"")} onClick={()=>setTab("council")} title="Council">◎</button><div className="rail-foot">LOCAL</div>
  </aside>
  <main className="main">
   <header className="topbar"><div><div className="eyebrow">JARVIS ECOSYSTEM / {tab==="chat"?"PRIVATE CHANNEL":tab==="council"?"COLLABORATION":tab==="tasks"?"INDEPENDENT WORK QUEUE":"AGENT MESSAGING"}{visualMode==="sharingan"?" / SHARINGAN FOCUS":""}</div><div className="top-title">{tab==="chat"?(selected?.name||"JARVIS"):tab==="council"?"The Council":tab==="tasks"?"Independent tasks":"Agent inbox"}</div></div><div className="top-actions"><span className="status-dot"/><span className="status-text">LOCAL RUNTIME</span><button className={"mode-toggle "+(visualMode==="sharingan"?"mode-active":"")} aria-pressed={visualMode==="sharingan"} title="Switch visual mode · Ctrl + Alt + H" onClick={()=>setVisualMode(mode=>mode==="cockpit"?"sharingan":"cockpit")}><span className="mode-eye" aria-hidden="true"><i/><i/><i/><b/></span><span>{visualMode==="sharingan"?"Sharingan mode":"Cockpit mode"}</span></button><button className={"guardian-toggle "+(guardianStopped?"guardian-stopped":"")} onClick={toggleGuardian} title="Ctrl + Alt + End activates emergency stop">{guardianStopped?"Resume tools":"Emergency stop"}</button><button className="quiet-button" onClick={()=>setTab("tasks")}>Tasks</button><button className="quiet-button" onClick={()=>{setTab("inbox");loadInbox();}}>Inbox</button><button className="quiet-button" onClick={()=>setConfigOpen(true)}>Model settings</button></div></header>
   {error&&<div className="error-banner">{error}<button onClick={()=>setError("")}>×</button></div>}
   {tab==="chat"?<div className="chat-layout">
    <section className="conversation-list"><button className="new-chat" onClick={newConversation}>＋ New conversation</button><div className="list-heading">RECENT</div>
     {conversations.map(c=><button key={c.id} className={"conversation-link "+(conversation?.id===c.id?"selected":"")} onClick={()=>openConversation(c)}>{c.title}</button>)}
     <div className="agent-note"><span className="mini-dot"/> {selected?.purpose}</div>
    </section>
    <section className="chat-stage">
     {visualMode==="sharingan"&&<div className="focus-hud"><div><small>ACTIVE AGENT</small><b>{selected?.name||"JARVIS"}</b></div><div><small>MODEL</small><b>{configured?provider+" / "+model:"NOT CONFIGURED"}</b></div><div><small>GUARDIAN</small><b className={guardianStopped?"hud-danger":"hud-good"}>{guardianStopped?"EMERGENCY STOP":"PROTECTION ACTIVE"}</b></div><div><small>APPROVAL QUEUE</small><b>{pendingActions.length} PENDING</b></div></div>}{pendingActions.length>0&&<div className="approval-queue"><div className="approval-title">OWNER APPROVAL REQUIRED · {pendingActions.length}</div>{pendingActions.map(a=><div className="approval-item" key={a.pending_id}><div><b>{a.tool_name}</b><small>{a.agent_id.toUpperCase()} · {String(a.arguments.path||a.arguments.app_id||a.arguments.url||"Review action details")}</small></div><div className="approval-buttons"><button onClick={()=>approvePending(a.pending_id)} disabled={busy}>Approve</button><button onClick={()=>rejectPending(a.pending_id)} disabled={busy}>Reject</button></div></div>)}</div>}
     {!conversation&&!messages.length?<div className="welcome"><div className="reactor"><div className="sharingan-symbol" aria-hidden="true"><i/><i/><i/><b/></div><div className="reactor-core"/><div className="reactor-ring ring-one"/><div className="reactor-ring ring-two"/><div className="reactor-cross"/></div><div className="welcome-kicker">SYSTEM ONLINE · {selected?.name||"JARVIS"}</div><h1>What are we working on?</h1><p>{selected?.purpose||"Your personal AI ecosystem."}</p>{!configured&&<button className="primary-button" onClick={()=>setConfigOpen(true)}>Connect this agent's model</button>}</div>
      :<div className="messages">{messages.map((m,i)=><div key={i} className={"message "+m.role}><div className="message-label">{m.role==="assistant"?(selected?.name||"AGENT"):"YOU"} {m.model&&<span>· {m.provider} / {m.model} {m.task_type?"· "+m.task_type:""}</span>}</div><div className="message-content">{m.content}</div></div>)}{busy&&<div className="thinking"><span/><span/><span/> {selected?.name} is thinking</div>}</div>}
     <div className="composer-wrap"><div className="composer"><textarea ref={composerRef} value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send();}}} placeholder={"Message "+(selected?.name||"JARVIS")+"..."} rows={1}/><button className="send-button" disabled={busy||!draft.trim()} onClick={send}>↑</button></div><div className="composer-hint">ENTER TO SEND · SHIFT + ENTER FOR NEW LINE · PRIVATE AGENT CONTEXT</div></div>
    </section>
   </div>:tab==="council"?<section className="council-page">
    <div className="council-intro"><div className="eyebrow">MULTI-AGENT SESSION</div><h1>Bring the minds together.</h1><p>Each agent proposes independently, reviews anonymously and then debates in two rounds.</p></div>
    <div className="council-card"><label>PROJECT BRIEF<textarea value={brief} onChange={e=>setBrief(e.target.value)} placeholder="Describe the problem, goal, constraints and what a successful outcome looks like..."/></label><div className="list-heading">SELECT PARTICIPANTS</div>
     <div className="participant-grid">{agents.map(a=><label key={a.id} className={"participant "+(participants.includes(a.id)?"chosen":"")}><input type="checkbox" checked={participants.includes(a.id)} onChange={()=>toggle(a.id)} disabled={Boolean(councilResult)}/><span className="participant-mark">{marks[a.id]}</span><span><b>{a.name}</b><small>{a.model_config?a.model_config.provider+" · "+a.model_config.model:"Model not configured"}</small></span></label>)}</div>
     <button className="primary-button" disabled={busy||!brief.trim()||!participants.length} onClick={startCouncil}>{busy?"Convening agents…":"Convene Council →"}</button>
    </div>
    {councilResult&&<div className="council-results"><div className="result-head"><span className="status-dot"/> COUNCIL PHASE: {councilResult.council.phase.toUpperCase()}</div><h2>Independent proposals</h2>{councilResult.proposals.map((p,i)=><article className="proposal" key={i}><div className="message-label">{names[p.agent_id]||p.agent_id}</div><p>{p.content}</p></article>)}<h2>Blind peer reviews</h2>{councilResult.reviews.map((r,i)=><article className="proposal" key={i}><div className="message-label">{names[r.reviewer_agent]||r.reviewer_agent}</div><p>{r.content}</p></article>)}<h2>Debate rounds</h2>{councilResult.debates.map((d,i)=><article className="proposal" key={i}><div className="message-label">ROUND {d.round_number} · {names[d.agent_id]||d.agent_id}</div><p>{d.content}</p></article>)}</div>}
    {councilResult&&councilId&&<div className="assignment-builder">
     <div className="list-heading">TURN THE DECISION INTO WORK</div>
     {!assignmentsCreated&&<div className="council-card">
      <label>TASK TITLE<input value={taskTitle} onChange={e=>setTaskTitle(e.target.value)} placeholder="e.g. Implement the local memory module"/></label>
      <label>ASSIGN TO<select value={taskAgent} onChange={e=>setTaskAgent(e.target.value)}>{participants.map(id=><option key={id} value={id}>{names[id]||id}</option>)}</select></label>
      <label>TASK DETAILS<textarea value={taskDescription} onChange={e=>setTaskDescription(e.target.value)} placeholder="Describe the deliverable, constraints and acceptance checks."/></label>
      <button className="quiet-button" onClick={addCouncilTask} disabled={!taskTitle.trim()||!taskDescription.trim()}>＋ Add task</button>
      {taskDrafts.map((t,i)=><div className="task-draft" key={i}><b>{t.title}</b><small>{names[t.agent_id]||t.agent_id}</small><button onClick={()=>setTaskDrafts(old=>old.filter((_,n)=>n!==i))}>Remove</button></div>)}
     </div>}
     {pendingActions.length>0&&<div className="approval-queue"><div className="approval-title">OWNER APPROVAL REQUIRED · {pendingActions.length}</div>{pendingActions.map(a=><div className="approval-item" key={a.pending_id}><div><b>{a.tool_name}</b><small>{a.agent_id.toUpperCase()} · {String(a.arguments.path||a.arguments.app_id||a.arguments.url||"Review action details")}</small></div><div className="approval-buttons"><button onClick={()=>approvePending(a.pending_id)} disabled={busy}>Approve</button><button onClick={()=>rejectPending(a.pending_id)} disabled={busy}>Reject</button></div></div>)}</div>}
     {assignmentResult&&<div className="council-results"><h2>Execution results · {assignmentResult.council.phase.toUpperCase()}</h2>{assignmentResult.assignments.map(a=><article className="proposal" key={a.id}><div className="message-label">{names[a.assigned_agent]||a.assigned_agent} · {a.status.toUpperCase()}</div><b>{a.title}</b><p>{a.result?.reply||a.result?.error||a.description}</p>{(a.status==="failed"||a.status==="blocked")&&<button className="quiet-button" onClick={()=>retryCouncilTask(a.id)} disabled={busy}>Retry task</button>}</article>)}{assignmentResult.decision&&<article className="proposal"><div className="message-label">FINAL COUNCIL DECISION · {names[assignmentResult.decision.lead_agent]||assignmentResult.decision.lead_agent}</div><p>{assignmentResult.decision.content}</p></article>}</div>}
     {assignmentResult?.council.phase!=="closed"&&<button className="primary-button" disabled={busy||(!assignmentsCreated&&!taskDrafts.length)} onClick={executeCouncil}>{busy?"Working…":assignmentResult?.council.phase==="peer_review"?"Finalize Council":assignmentResult?.council.phase==="execution"?"Resume execution":"Assign & execute tasks →"}</button>}
    </div>}
   </section>:tab==="tasks"?<section className="tasks-page">
    <div className="council-intro"><div className="eyebrow">INDEPENDENT AGENT EXECUTION</div><h1>{selected?.name||"Agent"} work queue</h1><p>Assign this agent a standalone deliverable. It runs in its own private conversation, keeps its own memory and reports progress here. Switch agents from the left rail to manage another worker.</p></div>
    <div className="council-card"><div className="list-heading">NEW ASSIGNMENT · {selected?.name?.toUpperCase()||"AGENT"}</div>
     {!configured&&<div className="key-note">Configure this agent's model before assigning work.</div>}
     <label>TASK TITLE<input value={independentTitle} onChange={e=>setIndependentTitle(e.target.value)} placeholder="e.g. Audit the project architecture"/></label>
     <label>DELIVERABLE & ACCEPTANCE CHECKS<textarea value={independentInstructions} onChange={e=>setIndependentInstructions(e.target.value)} placeholder="Describe the outcome, constraints, expected files or findings, and how the agent should verify completion."/></label>
     <button className="primary-button" disabled={busy||!configured||!independentTitle.trim()||!independentInstructions.trim()} onClick={createIndependentTask}>{busy?"Assigning…":"Assign independent task →"}</button>
    </div>
    <div className="list-heading">TASK HISTORY · AUTO-REFRESHING</div>
    {agentTasks.length===0?<div className="empty-inbox">No tasks assigned to {selected?.name||"this agent"} yet.</div>:agentTasks.map(task=><article className="proposal task-card" key={task.id}><div className="message-label">{task.agent_id.toUpperCase()} · {task.status.replaceAll("_"," ").toUpperCase()}</div><h3>{task.title}</h3><p>{task.result?.reply||task.error||task.instructions}</p><small>Updated {new Date(task.updated_at*1000).toLocaleString()}</small>{task.status==="awaiting_approval"&&<button className="quiet-button" onClick={()=>resumeIndependentTask(task.id)} disabled={busy}>Resume after approval</button>}</article>)}
   </section>:<section className="inbox-page">
    <div className="council-intro"><div className="eyebrow">AGENT-TO-AGENT COMMUNICATION</div><h1>Invitations & responses</h1><p>Agents can invite one another to collaborate. The receiving agent must accept, decline or propose another time.</p></div>
    {inbox.length===0?<div className="empty-inbox">No agent invitations yet.</div>:inbox.map(m=><article className="proposal inbox-item" key={m.id}><div className="message-label">{names[m.sender]||m.sender} → {names[m.recipient]||m.recipient} · {m.status.toUpperCase()}</div><h3>{m.subject}</h3><p>{m.body}</p>{m.proposed_time&&<small>Proposed: {m.proposed_time}</small>}{m.reply&&<p className="inbox-reply">Reply: {m.reply} {m.reply_time||""}</p>}{m.status==="pending"&&<div className="approval-buttons"><button onClick={()=>respondToInvite(m,"accept")} disabled={busy}>Accept</button><button onClick={()=>respondToInvite(m,"decline")} disabled={busy}>Decline</button><input type="datetime-local" value={rescheduleTimes[m.id]||""} onChange={e=>setRescheduleTimes(old=>({...old,[m.id]:e.target.value}))}/><button onClick={()=>respondToInvite(m,"reschedule")} disabled={busy||!rescheduleTimes[m.id]}>Propose time</button></div>}</article>)}
   </section>}
  </main>
  {visualMode==="sharingan"&&<nav className="sharingan-dock" aria-label="Sharingan quick actions"><button onClick={()=>{setTab("chat");setTimeout(()=>composerRef.current?.focus(),0);}}><span>⌨</span>Type</button><button onClick={()=>setTab("council")}><span>◎</span>Council</button><button onClick={()=>setTab("tasks")}><span>▤</span>Tasks</button><button onClick={()=>{setTab("inbox");loadInbox();}}><span>✉</span>Inbox</button><button onClick={()=>setConfigOpen(true)}><span>⚙</span>Models</button><button onClick={toggleGuardian}><span>⏻</span>{guardianStopped?"Resume":"Stop"}</button><button onClick={()=>setVisualMode("cockpit")}><span>◉</span>Cockpit</button></nav>}
  {configOpen&&<div className="modal-backdrop" onClick={()=>setConfigOpen(false)}><div className="settings-modal" onClick={e=>e.stopPropagation()}><button className="modal-close" onClick={()=>setConfigOpen(false)}>×</button><div className="eyebrow">AGENT CONFIGURATION</div><h2>{selected?.name} model</h2><p>Choose this agent's model independently. Changing providers does not change its identity or conversation history.</p>
   <label>APPLY MODEL TO<select value={routeType} onChange={e=>changeRoute(e.target.value)}><option value="default">Default / all un-routed tasks</option><option value="fast">Fast tasks</option><option value="reasoning">Deep reasoning</option><option value="research">Research / OSINT</option><option value="coding">Coding / implementation</option><option value="security">Cybersecurity</option><option value="creative">Creative tasks</option></select></label><label>PROVIDER<select value={provider} onChange={e=>{setProvider(e.target.value);setModel(e.target.value==="gemini"?"gemini-2.5-flash":e.target.value==="ollama"?"qwen3:4b":"gpt-4o-mini");if(e.target.value==="ollama")setBaseUrl("http://127.0.0.1:11434");else setBaseUrl("");}}><option value="gemini">Gemini Developer API</option><option value="openai-compatible">OpenAI-compatible API</option><option value="ollama">Ollama (local / offline)</option></select></label>
   <label>MODEL<input value={model} onChange={e=>setModel(e.target.value)} placeholder="Model identifier"/></label><label>BASE URL <small>(optional for compatible APIs)</small><input value={baseUrl} onChange={e=>setBaseUrl(e.target.value)} placeholder="https://provider.example/v1"/></label>
   <label>TEMPERATURE<input type="number" min="0" max="2" step="0.1" value={temperature} onChange={e=>setTemperature(e.target.value)}/></label>
   <label>OWNER TOKEN <small>(only if JARVIS_OWNER_TOKEN is configured)</small><input type="password" value={token} onChange={e=>{setToken(e.target.value);ownerToken=e.target.value;sessionStorage.setItem("jarvis-owner-token",e.target.value);}} placeholder="Optional local owner token"/></label><div className="key-note">Cloud API keys stay on the machine in environment variables: GEMINI_API_KEY or OPENAI_COMPATIBLE_API_KEY. Ollama runs locally and needs no cloud key. Google AI Pro is not itself a Gemini API key.</div>
   <button className="primary-button full" disabled={busy||!model.trim()} onClick={saveModel}>{busy?"Saving…":"Save model configuration"}</button>
  </div></div>}
 </div>;
}
