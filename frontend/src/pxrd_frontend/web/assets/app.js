"use strict";
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="pxrd-token"]').content;
const api = async (path, body) => {
  const options = {headers: {"X-PXRD-Token": token}};
  if (body !== undefined) {options.method = "POST"; options.headers["Content-Type"] = "application/json"; options.body = JSON.stringify(body);}
  const response = await fetch("/api/" + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed");
  return result;
};
const message = text => $("message").textContent = text || "";
const groups = [
 ["Reference data", [["cache_file","PXRD cache (.npz)","cache"],["composition_file","Composition CSV","composition"],["mmap_dir","Memory-mapped cache directory"]]],
 ["Parallel processing", [["nproc","CPU worker processes"],["ranges_per_process","Ranges per process"],["extraction_buffer_size","Extraction buffer (bytes)"],["rebuild_mmap_cache","Force rebuild of memory-mapped cache"]]],
 ["Instrument geometry & matching", [["wavelength","Wavelength (Å)"],["two_theta_tolerance","2θ tolerance (degrees)"],["subclass_count","Subclass strata"],["top_n","Top matches"],["intensity_match_threshold","Intensity threshold"],["intensity_quality_near","Intensity quality (near)"],["intensity_quality_floor","Intensity quality (floor)"],["intensity_quality_decay","Intensity quality decay"],["missing_peak_penalty","Missing-peak penalty"]]],
 ["Subclass guards", [["subclass_max_share","Maximum subclass share"],["extra_peak_penalty","Unexplained-peak penalty"],["extra_peak_min_intensity","Minimum simulated intensity"],["shared_peak_credit","Shared peak credit"]]],
 ["Composition", [["excluded_elements","Excluded elements"],["target_composition_known","Known target composition"],["target_composition","Target formula"],["compositional_guess_enabled","Enable compositional guess"],["compositional_guess_composition","Guess formula"]]],
 ["Perturbation", [["perturbation_enabled","Enable perturbation experiments"],["perturbation_range","Maximum 2θ shift (± degrees)"],["perturbation_count","Number of runs"]]],
 ["Output paths", [["output_figure","Output PNG (blank = alongside experiment)"],["output_matchlist","Output CSV (blank = alongside experiment)"]]]
];
let initial, offset=0, selected=null, selectedName="", generation=-1, runCount=-1, runStatus="idle", displayed=null;
let fileTarget="", fileKind="", directoryData, pageSize=100, pollTimer;
const el = (tag, cls, text) => { const node=document.createElement(tag); if(cls)node.className=cls;if(text!==undefined)node.textContent=text;return node; };
function tab(name){for(const b of document.querySelectorAll("[data-tab]"))b.classList.toggle("active",b.dataset.tab===name);for(const p of document.querySelectorAll(".panel"))p.hidden=p.id!==name}
for(const b of document.querySelectorAll("[data-tab]"))b.onclick=()=>tab(b.dataset.tab);
function button(text, fn, title){const b=el("button","",text);b.type="button";b.onclick=fn;if(title)b.title=title;return b}
function makeFields(){
 $("fields").replaceChildren();
 for(const [title,fields] of groups){
  const box=el("div","fieldgroup"),grid=el("div","fieldgrid");box.append(el("h3","",title),grid);
  for(const [key,label,kind] of fields){
   const value=key in initial.match?initial.match[key]:initial.desktop[key], wrapper=el("label","field"),input=el("input");
   input.id=key; input.dataset.valueType=typeof value; input.value=value??"";
   if(typeof value==="boolean"){wrapper.classList.add("checkbox");input.type="checkbox";input.checked=value;wrapper.append(input,el("span","",label))}
   else {
    if(typeof value==="number"){input.type="number";input.step=Number.isInteger(value)&&["nproc","ranges_per_process","extraction_buffer_size","subclass_count","top_n","perturbation_count"].includes(key)?"1":"any"}
    wrapper.append(el("span","",label));
    if(kind){wrapper.classList.add("full");const row=el("div","pathrow");row.append(input,button("Browse",()=>browse(key,kind)),button("▶",()=>discover([key]),"Find Path in Your Computer"));const status=el("small");status.id=key+"-status";wrapper.append(row,status)}
    else {if(["mmap_dir","output_figure","output_matchlist"].includes(key))wrapper.classList.add("full");wrapper.append(input)}
   }
   grid.append(wrapper);
  }
  $("fields").append(box);
 }
 $("experimental_file").value=initial.desktop.experimental_file;
 $("xaxis").value=initial.desktop.x_axis_mode;$("yaxis").value=initial.desktop.y_axis_mode;$("target-search").value=initial.desktop.target_search;
}
async function discover(keys){
 const snapshot=Object.fromEntries(keys.map(key=>[key,$(key).value]));
 for(const key of keys)$(key+"-status").textContent="Finding path…";
 try{
  const found=await api("discover",snapshot);
  for(const key of keys){if($(key).value!==snapshot[key]){$(key+"-status").textContent="Path edited manually";continue}
   if(found[key].path)$(key).value=found[key].path;$(key+"-status").textContent=found[key].message}
 }catch(e){for(const key of keys)$(key+"-status").textContent=e.message}
}
function collect(){
 const match={};for(const key of Object.keys(initial.match)){
   const node=$(key);if(!node){match[key]=initial.match[key];continue}
   const type=node.dataset.valueType;
   if(type==="boolean")match[key]=node.checked;
   else if(type==="number") {if(node.value.trim()==="")throw new Error(key+" is required");match[key]=Number(node.value)}
   else match[key]=node.value;
 }
 const desktop={experimental_file:$("experimental_file").value,output_figure:$("output_figure").value,output_matchlist:$("output_matchlist").value,x_axis_mode:$("xaxis").value,y_axis_mode:$("yaxis").value};
 return {match,desktop};
}
async function browse(key,kind){
 fileTarget=key;fileKind=kind;$("file-dialog").showModal();
 const path=$(key).value; // Server resolves the project root by default.
 await directory(path ? path.replace(/[\\/][^\\/]*$/, "") : "").catch(()=>directory(""));
}
async function directory(path){
 const data=await api("files?"+new URLSearchParams({path,kind:fileKind}));directoryData=data;$("directory").value=data.path;
 const entries=$("directory-entries");entries.replaceChildren();
 for(const item of data.entries)entries.append(button((item.directory?"📁 ":"  ")+item.name,async()=>{if(item.directory){try{await directory(item.path)}catch(e){message(e.message)}}else{$(fileTarget).value=item.path;$("file-dialog").close()}}));
 if(!data.entries.length)entries.append(el("p","","No matching files in this directory."));
}
$("close-dialog").onclick=()=>$("file-dialog").close();
$("open-directory").onclick=()=>directory($("directory").value).catch(e=>message(e.message));
for(const key of ["parent","home","root"])$(key).onclick=()=>directory(directoryData?.[key]||"").catch(e=>message(e.message));
for(const b of document.querySelectorAll("[data-browse]"))b.onclick=()=>browse(b.dataset.browse,b.dataset.kind).catch(e=>message(e.message));
$("reset").onclick=()=>{makeFields();discover(["cache_file",...(initial.match.composition_file?["composition_file"]:[])])};
$("run").onclick=async()=>{
 message("");$("run").disabled=true;
 try{await api("start",collect());selected=null;displayed=null;tab("results");await poll()}
 catch(e){message(e.message);$("run").disabled=false}
};
async function poll(){
 const status=await api("status");
 $("run").disabled=status.state==="running";$("status").textContent=status.state==="running"?`Run ${status.progress[0]}/${status.progress[1]} · ${status.progress[2]}/${status.progress[3]}`:status.state==="done"?"Complete":status.state==="error"?"Failed":"Ready";
 const [run,total,done,steps]=status.progress;$("progress").value=status.state==="done"?100:(total?100*((run-1)+(steps?done/steps:0))/total:0);
 $("logs").textContent=status.logs.join("\n")||"No matching run yet.";
 if(status.error&&runStatus!==status.state)message(status.error);
 const reset=status.generation!==generation;
 if(reset||runCount!==status.runs.length){
  const previous=$("runs").value;generation=status.generation;runCount=status.runs.length;
  $("runs").replaceChildren();
  for(const r of status.runs){const option=el("option","",`Run ${r.id+1} · ${r.shift.toFixed(4)}°`);option.value=r.id;$("runs").append(option)}
  if(!reset&&previous!==""&&status.runs[Number(previous)])$("runs").value=previous;
  else {selected=null;offset=0;}
  if(status.runs.length)await showRows(!reset&&selected!==null);else{$("rows").replaceChildren();$("page").textContent="No results";draw(null)}
 }
 const r=status.runs[Number($("runs").value)];
 $("run-summary").textContent=r?`${r.structures.toLocaleString()} / ${r.total_structures.toLocaleString()} structures · ${r.seconds.toFixed(2)} s`:"";
 runStatus=status.state;
}
async function showRows(keep=false){
 if(!$("runs").options.length)return;
 const run=$("runs").value,kind=$("kind").value;
 const data=await api("rows?"+new URLSearchParams({run,kind,offset:String(offset),limit:String(pageSize)}));
 if(run!==$("runs").value||kind!==$("kind").value)return;
 const rows=$("rows");rows.replaceChildren();
 for(const r of data.rows){const tr=el("tr");tr.dataset.index=r.structure_index;
  const values=[r.rank??"—",r.display_id,r.composition??initial.match.target_composition,r.score===null||r.score===undefined?"—":r.score.toFixed(6),r.percentile===undefined?"—":r.percentile.toFixed(2)+"%"];
  for(const value of values)tr.append(el("td","",String(value)));
  tr.onclick=()=>selectRow(r.structure_index,r.display_id).catch(e=>message(e.message));
  if(selected===r.structure_index)tr.classList.add("selected");rows.append(tr)}
 $("page").textContent=data.total?`${offset+1}–${Math.min(offset+pageSize,data.total)} of ${data.total.toLocaleString()}`:"No results";
 $("previous").disabled=offset===0;$("next").disabled=offset+pageSize>=data.total;
 if(!keep&&data.rows.length)await selectRow(data.rows[0].structure_index,data.rows[0].display_id);
 if(!data.rows.length&&!keep){selected=null;draw(null)}
}
async function selectRow(index,name){
 selected=index;selectedName=name;const run=$("runs").value;
 for(const row of $("rows").children)row.classList.toggle("selected",Number(row.dataset.index)===index);
 const trace=await api("plot?"+new URLSearchParams({run,index:String(index),x:$("xaxis").value,y:$("yaxis").value}));
 if(selected===index&&$("runs").value===run){displayed=trace;$("plot-title").textContent=name+" · simulated vs experimental";draw(trace)}
}
function draw(trace){
 const canvas=$("plot"),ctx=canvas.getContext("2d"),w=canvas.width,h=canvas.height;
 ctx.fillStyle="#fff";ctx.fillRect(0,0,w,h);if(!trace)return;
 let min=Infinity,max=-Infinity;for(const series of [trace.simulated,trace.experimental])for(const x of series.x){min=Math.min(min,x);max=Math.max(max,x)}
 if(!Number.isFinite(min))return;if(max===min){min-=1;max+=1}const pad=(max-min)*.02;min-=pad;max+=pad;
 const left=74,right=w-28,graphHeight=170,x=v=>left+(right-left)*(v-min)/(max-min);
 for(const [index,key,color] of [[0,"simulated","#2463c3"],[1,"experimental","#008578"]]){
  const top=40+index*235,base=top+graphHeight;ctx.font="16px system-ui";ctx.fillStyle="#2e455c";ctx.fillText(key[0].toUpperCase()+key.slice(1),left,top-13);
  ctx.font="13px system-ui";for(const y of [0,25,50,75,100]){const yy=base-y*graphHeight/105;ctx.strokeStyle="#e3e9ee";ctx.beginPath();ctx.moveTo(left,yy);ctx.lineTo(right,yy);ctx.stroke();ctx.fillStyle="#586b7d";ctx.fillText(String(y),left-33,yy+4)}
  ctx.strokeStyle=color;ctx.lineWidth=1.3;ctx.beginPath();const s=trace[key];for(let i=0;i<s.x.length;i++){ctx.moveTo(x(s.x[i]),base);ctx.lineTo(x(s.x[i]),base-s.y[i]*graphHeight/105)}ctx.stroke();ctx.lineWidth=1;
  ctx.strokeStyle="#8190a1";ctx.beginPath();ctx.moveTo(left,top);ctx.lineTo(left,base);ctx.lineTo(right,base);ctx.stroke();
  if(index===1){for(let i=0;i<=7;i++){const v=min+(max-min)*i/7;ctx.fillText(v.toFixed(2),x(v)-15,base+20)}ctx.fillText(trace.x_label,w/2-40,base+45)}
 }
 ctx.save();ctx.translate(16,h/2);ctx.rotate(-Math.PI/2);ctx.fillStyle="#586b7d";ctx.fillText(trace.y_label,-40,0);ctx.restore();
}
$("runs").onchange=$("kind").onchange=()=>{offset=0;selected=null;showRows().catch(e=>message(e.message))};
$("previous").onclick=()=>{offset=Math.max(0,offset-pageSize);showRows().catch(e=>message(e.message))};
$("next").onclick=()=>{offset+=pageSize;showRows().catch(e=>message(e.message))};
$("xaxis").onchange=$("yaxis").onchange=()=>{if(selected!==null)selectRow(selected,selectedName).catch(e=>message(e.message))};
$("search").onclick=async()=>{
 try{const r=await api("search?"+new URLSearchParams({formula:$("target-search").value}));$("search-summary").textContent=`${r.formula}: ${r.total} matches · ${r.unique} unique structures · ${r.runs} runs`;const box=$("search-hits");box.replaceChildren();for(const hit of r.hits)box.append(button(`Run ${hit.run+1}: ${hit.display_id}`,()=>{$("runs").value=hit.run;offset=0;showRows(true).then(()=>selectRow(hit.structure_index,hit.display_id)).catch(e=>message(e.message))}))}catch(e){message(e.message)}
};
async function save(kind){
 if(!$("runs").options.length)throw new Error("No result to save");
 const payload={run:Number($("runs").value),kind,path:$(kind==="figure"?"output_figure":"output_matchlist").value,x_mode:$("xaxis").value,y_mode:$("yaxis").value};if(selected!==null)payload.index=selected;
 const data=await api("save",payload);message("Saved: "+data.path);
}
$("save-csv").onclick=()=>save("csv").catch(e=>message(e.message));$("save-figure").onclick=()=>save("figure").catch(e=>message(e.message));
(async()=>{try{initial=await api("config");makeFields();await poll();discover(["cache_file",...(initial.match.composition_file?["composition_file"]:[])]);const tick=async()=>{try{await poll()}catch(e){message(e.message)}finally{pollTimer=setTimeout(tick,800)}};pollTimer=setTimeout(tick,800)}catch(e){message(e.message)}})();
