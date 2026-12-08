const tg = window.Telegram?.WebApp;
if (tg) { tg.ready(); tg.expand(); }
const initData = tg?.initData || "";
const headers = () => ({ "Content-Type":"application/json", "X-Telegram-Init-Data":initData });
const $ = id => document.getElementById(id);
let chosen = null;
function toast(msg){ const t=$("toast"); t.textContent=msg; t.classList.add("show"); setTimeout(()=>t.classList.remove("show"),3200); }
async function api(path, opts={}) {
  const r=await fetch(path,{...opts,headers:{...headers(),...(opts.headers||{})}});
  const d=await r.json().catch(()=>({detail:"Server response error"}));
  if(!r.ok) throw new Error(d.detail||d.message||"Request failed");
  return d;
}
function view(name){
  ["packages","servers","orders"].forEach(v=>$(v+"View").classList.toggle("hidden",v!==name));
  document.querySelectorAll("[data-view]").forEach(b=>b.classList.toggle("active",b.dataset.view===name));
  if(name==="servers") loadServers(); if(name==="orders") loadOrders();
}
document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>view(b.dataset.view)));
async function loadPackages(){
  try{
    if(!initData){ $("packages").innerHTML='<div class="notice">Open this Mini App from the PRIME VPS HUB Telegram bot to load live packages.</div>'; return; }
    const d=await api("/api/packages");
    $("packages").innerHTML=d.packages.map(p=>`<article class="package-card"><div class="package-top"><span class="package-chip">CLOUD VPS</span><span class="live-dot">● Available</span></div><h3>${esc(p.name)}</h3><p class="muted">${esc(p.description||"Reliable cloud server")}</p><div class="specs">${specText(p.specs)}</div><div class="price-row"><div><small>Starting from</small><strong>${p.selling_price?`৳${esc(p.selling_price)}`:"Price not set"}</strong></div><button class="btn ${p.available?"primary":"disabled"}" ${p.available?"":"disabled"} data-buy="${esc(p.name)}">Buy VPS <span>↗</span></button></div></article>`).join("")||'<div class="notice">No packages returned by provider.</div>';
    document.querySelectorAll("[data-buy]").forEach(b=>b.onclick=()=>openCheckout(b.dataset.buy));
  }catch(e){$("packages").innerHTML=`<div class="notice error">${esc(e.message)}</div>`;}
}
function specText(o){if(!o||typeof o!=="object")return "";return Object.entries(o).filter(([k,v])=>!["name","package","id","your_price","price"].includes(k)&&["string","number"].includes(typeof v)).slice(0,4).map(([k,v])=>`<span>${esc(k.replaceAll("_"," "))}: <b>${esc(v)}</b></span>`).join("");}
function esc(v){return String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function openCheckout(name){chosen=name;$("selectedPackage").textContent="Selected package: "+name;$("modal").classList.remove("hidden");}
$("closeModal").onclick=()=>$("modal").classList.add("hidden");
$("payBtn").onclick=async()=>{
  const cus_name=$("customerName").value.trim(),cus_email=$("customerEmail").value.trim();
  if(!cus_name||!cus_email){toast("Enter your name and email.");return;}
  $("payBtn").disabled=true;$("payBtn").textContent="Creating secure payment…";
  try{const d=await api("/api/payment/start",{method:"POST",body:JSON.stringify({package_name:chosen,cus_name,cus_email})});location.href=d.payment_url;}
  catch(e){toast(e.message);$("payBtn").disabled=false;$("payBtn").innerHTML='Continue to Payment <span>↗</span>';}
};
async function loadServers(){
 try{const d=await api("/api/vps");$("serverCount").textContent=d.vps.length;$("servers").innerHTML=d.vps.map(v=>`<article class="package-card"><div class="package-top"><span class="package-chip">YOUR SERVER</span><span class="live-dot">${esc(v.status)}</span></div><h3>${esc(v.name)}</h3><p class="muted">${esc(v.package)}</p><div class="server-details">${Object.entries(v.details||{}).filter(([k])=>["domain","ip","panel_url","expires_at"].includes(k)).map(([k,val])=>`<div><small>${esc(k)}</small><b>${esc(val)}</b></div>`).join("")}</div><div class="power-actions">${["start","stop","restart"].map(a=>`<button class="btn small ghost" data-power="${a}" data-name="${esc(v.name)}">${a.toUpperCase()}</button>`).join("")}</div></article>`).join("")||'<div class="notice">You have no VPS yet. Explore packages to get started.</div>';
 document.querySelectorAll("[data-power]").forEach(b=>b.onclick=async()=>{b.disabled=true;try{await api(`/api/vps/${encodeURIComponent(b.dataset.name)}/power`,{method:"POST",body:JSON.stringify({action:b.dataset.power})});toast("Power action sent.");}catch(e){toast(e.message);}finally{b.disabled=false;}});
 }catch(e){$("servers").innerHTML=`<div class="notice error">${esc(e.message)}</div>`;}
}
async function loadOrders(){try{const d=await api("/api/orders");$("orders").innerHTML=d.orders.map(o=>`<article class="package-card compact"><div><b>${esc(o.order_code)}</b><p class="muted">${esc(o.package)} · ৳${esc(o.amount)}</p></div><span class="status">${esc(o.status)}</span></article>`).join("")||'<div class="notice">No orders yet.</div>';}catch(e){$("orders").innerHTML=`<div class="notice error">${esc(e.message)}</div>`;}}
$("reloadPackages").onclick=loadPackages;
$("profileBtn").onclick=()=>toast(tg?.initDataUnsafe?.user?.first_name ? `Signed in as ${tg.initDataUnsafe.user.first_name}` : "Open PRIME VPS HUB from Telegram to sign in.");
if(new URLSearchParams(location.search).get("payment")==="verified")toast("Payment verified. Check My VPS for provisioning status.");
loadPackages();
