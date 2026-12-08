"use strict";
// Beginner UX, locally persisted scenario summaries, and read-only Wallet Standard discovery.
(() => {
  const form=$("settings");
  function mode(pro){document.body.classList.toggle("pro-mode",pro);$("basicMode").setAttribute("aria-pressed",String(!pro));$("proMode").setAttribute("aria-pressed",String(pro))}
  $("basicMode").onclick=()=>mode(false);$("proMode").onclick=()=>mode(true);$("showFees").onclick=()=>mode(true);
  function risk(){const cap=N(form.elements.capital.value),order=N(form.elements.order_usd.value),pct=cap>0?order/cap*100:Infinity;
    const invalid=!(cap>0&&order>0&&pct<=5);$("riskPreview").classList.toggle("invalid",invalid);
    $("riskPreview").textContent=invalid?"Kiểm tra vốn và giá trị lệnh: tối đa 5% vốn ban đầu.":"Mỗi lệnh dùng "+fmt(pct,2)+"% vốn ảo · tối đa "+usd(cap*.05)+".";
  }
  form.addEventListener("input",risk);
  function preset(cap,order){form.elements.capital.value=cap;form.elements.order_usd.value=order;risk()}
  document.querySelectorAll(".preset").forEach(b=>b.onclick=()=>preset(b.dataset.cap,b.dataset.order));
  $("quickStart").onclick=()=>{form.reset();preset("2000","20");form.requestSubmit($("run"))};
  function show(id){const el=$(id);if(!el.open)el.showModal()}
  $("helpOpen").onclick=$("guideOpen").onclick=()=>show("helpDialog");
  document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(b.dataset.close).close());
  const stateCopy={
    "SẴN SÀNG":["Sẵn sàng thử nghiệm","Chọn vốn ảo rồi bắt đầu; không cần kết nối ví."],
    "ĐANG PHÁT":["Đang phát lại giao dịch","Dữ liệu lịch sử được phát theo từng tick. Không có lệnh gửi lên blockchain."],
    "TẠM DỪNG":["Đã tạm dừng","Bấm tiếp tục hoặc +1 tick để quan sát từng điểm."],
    "ĐÃ DỪNG":["Đã dừng mô phỏng","Không phát thêm tick. Đặt lại để bắt đầu phiên mới; vị thế mô phỏng không bị giả lập bán."],
    "HOÀN TẤT":["Đã hoàn thành lượt thử","Xem lãi/lỗ, sổ lệnh và tải báo cáo trước khi đổi thông số."]
  };
  document.addEventListener("qbk:status",e=>{const copy=stateCopy[e.detail];if(copy){set("plainState",copy[0]);set("plainExplain",copy[1])}});
  async function health(){try{const res=await fetch("/api/health",{cache:"no-store",signal:AbortSignal.timeout(3000)});const data=await res.json();if(!res.ok||data.status!=="ok"||data.live_execution!==false)throw Error("unavailable");set("healthState","Engine mô phỏng sẵn sàng");$("healthState").className="positive";set("healthDetail","Kiểm tra lúc "+new Date().toLocaleTimeString("vi-VN")+" · không có RPC trực tiếp.")}catch{set("healthState","Mất kết nối máy chủ");$("healthState").className="negative";set("healthDetail","Không thể xác nhận server. Dữ liệu replay đã tải có thể vẫn phát.")}}
  health();setInterval(health,20000);

  // Store completed reports' summary only, never wallet addresses or credentials.
  const HISTORY_KEY="qbk.paper.history.v2";let history=[];
  function validateRow(r){return r&&Number.isInteger(r.run)&&r.run>0&&["initial","order","equity","pnl"].every(k=>typeof r[k]==="string"&&r[k].length<128&&Number.isFinite(N(r[k])))&&typeof r.open==="boolean"}
  try{const raw=JSON.parse(localStorage.getItem(HISTORY_KEY)||"[]");history=Array.isArray(raw)?raw.filter(validateRow).slice(0,20):[]}catch{set("historyNotice","Không đọc được bộ nhớ trình duyệt; lưu tạm trong phiên này.")}
  scenario=history.reduce((max,r)=>Math.max(max,r.run),0);
  function paintHistory(){const table=$("history");table.replaceChildren();if(!history.length){empty(table,6,"Chưa hoàn thành lượt replay");return}for(const r of history){const tr=node("tr"),p=node("td",signed(r.pnl),"amount");color(p,N(r.pnl));tr.append(node("td","#"+r.run),node("td",usd(r.initial)),node("td",usd(r.order)),node("td",usd(r.equity)),p,node("td",r.open?"Còn mở":"Đã đóng"));table.append(tr)}}
  function persist(){try{localStorage.setItem(HISTORY_KEY,JSON.stringify(history));set("historyNotice","Lưu tối đa 20 lượt hoàn thành trong trình duyệt này. Không lưu thông tin ví.")}catch{set("historyNotice","Không lưu được trên thiết bị; lịch sử chỉ còn trong phiên hiện tại.")}}
  document.addEventListener("qbk:completed",e=>{const {run,report:r}=e.detail;history.unshift({run,initial:r.initial_usd,order:r.assumptions.order_usd,equity:r.final_equity_usd,pnl:r.pnl_usd,open:!!r.open_positions});history=history.slice(0,20);persist();paintHistory()});
  $("clearHistory").onclick=()=>{if(confirm("Xóa lịch sử replay lưu trong trình duyệt này?")){history=[];persist();paintHistory()}};
  paintHistory();risk();mode(false);

  // Wallet Standard app registration handshake. No transaction or message signing.
  const wallets=new Set();let selected=null,accounts=[],address=null,unsubscribe=null,connecting=false,epoch=0,watchOnly=false;
  const solana=chain=>typeof chain==="string"&&chain.startsWith("solana:");
  const usable=w=>{try{return typeof w.name==="string"&&Array.isArray(w.chains)&&w.chains.some(solana)&&typeof w.features?.["standard:connect"]?.connect==="function"}catch{return false}};
  function validAddress(s){if(typeof s!=="string"||s.length<32||s.length>44)return false;const alphabet="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";let v=0n;for(const ch of s){const p=alphabet.indexOf(ch);if(p<0)return false;v=v*58n+BigInt(p)}let bytes=0;while(v>0n){bytes++;v>>=8n}let zero=0;while(s[zero]==="1")zero++;return bytes+zero===32}
  const short=s=>s.slice(0,5)+"…"+s.slice(-5);
  const detach=()=>{if(typeof unsubscribe==="function"){try{unsubscribe()}catch{}}unsubscribe=null};
  function updateWallet(){const linked=!!address;set("walletSummary",linked?(watchOnly?"Theo dõi ":"Đã kết nối ")+short(address):"Chưa kết nối");set("walletHint",linked?(watchOnly?"Chỉ xem địa chỉ; chưa xác minh sở hữu.":"Chỉ đọc địa chỉ · chưa có số dư on-chain."):"Không bắt buộc khi thử nghiệm.");set("walletOpen",linked?short(address):"Kết nối ví");$("accountBox").hidden=!linked;
    $("walletAccount").replaceChildren();for(const a of accounts){const o=node("option",short(a.address));o.value=a.address;$("walletAccount").append(o)}
    $("walletAccount").hidden=watchOnly;$("walletAccount").previousElementSibling.hidden=watchOnly;$("walletAccount").value=address||"";set("walletAddress",address||"");drawWallets();
  }
  function drawWallets(){const list=$("walletList");list.replaceChildren();const supported=[...wallets].filter(usable);if(!supported.length){list.append(node("div","Chưa phát hiện ví Solana tương thích. Mở bằng trình duyệt có ví hoặc dùng ví ảo; có thể nhập địa chỉ công khai bên dưới.","wallet-empty"));return}
    for(const w of supported){const b=node("button",undefined,"wallet-row");b.type="button";b.disabled=connecting||!!selected||watchOnly;b.append(node("span",w.name.slice(0,80)),node("span","Kết nối →"));b.onclick=()=>connect(w);list.append(b)}
  }
  function register(...items){for(const w of items){if(w&&typeof w==="object")wallets.add(w)}drawWallets();return()=>{for(const w of items){wallets.delete(w);if(selected===w){epoch++;detach();selected=null;accounts=[];address=null;watchOnly=false;connecting=false;updateWallet();set("walletMessage","Ví đã hủy đăng ký.")}}drawWallets()}}
  const registration=Object.freeze({register});
  window.addEventListener("wallet-standard:register-wallet",e=>{try{if(typeof e.detail==="function")e.detail(registration)}catch{}});
  window.dispatchEvent(new CustomEvent("wallet-standard:app-ready",{detail:registration}));
  function readAccounts(items){return Array.isArray(items)?items.filter(a=>a&&validAddress(a.address)&&Array.isArray(a.chains)&&a.chains.some(solana)):[]}
  async function connect(w){if(connecting||selected||watchOnly||!usable(w))return;connecting=true;const current=++epoch;drawWallets();set("walletMessage","Đang chờ bạn cho phép xem địa chỉ trong ví…");try{
      const result=await w.features["standard:connect"].connect();
      if(current!==epoch)return;
      const list=readAccounts(result?.accounts);
      if(!list.length)throw Error("no-solana-account");
      selected=w;accounts=list;address=list[0].address;watchOnly=false;
      const events=w.features["standard:events"];
      if(typeof events?.on==="function")unsubscribe=events.on("change",change=>{if(selected!==w)return;if(change?.accounts!==undefined){accounts=readAccounts(change.accounts);if(!accounts.length){epoch++;detach();selected=null;address=null;connecting=false;updateWallet();set("walletMessage","Ví đã ngắt hoặc không còn tài khoản Solana.");return}if(!accounts.some(a=>a.address===address))address=accounts[0].address;updateWallet()}});
      set("walletMessage","Đã nhận địa chỉ công khai. Không có yêu cầu ký hoặc gửi giao dịch.");
    }catch{if(current!==epoch)return;detach();selected=null;accounts=[];address=null;set("walletMessage","Không kết nối được hoặc người dùng đã từ chối. Hãy chọn ví có tài khoản Solana rồi thử lại.")}
    finally{if(current===epoch){connecting=false;updateWallet()}}
  }
  $("walletOpen").onclick=()=>{drawWallets();show("walletDialog")};
  $("walletAccount").onchange=()=>{if(accounts.some(a=>a.address===$("walletAccount").value)){address=$("walletAccount").value;updateWallet()}};
  $("walletDisconnect").onclick=async()=>{if(connecting)return;const w=selected;epoch++;detach();selected=null;accounts=[];address=null;watchOnly=false;connecting=true;updateWallet();try{const f=w?.features?.["standard:disconnect"];if(typeof f?.disconnect==="function")await f.disconnect();set("walletMessage","Đã ngắt kết nối trên QBK.")}catch{set("walletMessage","Đã xóa kết nối trong QBK. Nếu cần, thu hồi quyền tại ứng dụng ví.")}finally{connecting=false;updateWallet()}};
  $("watchForm").onsubmit=e=>{e.preventDefault();$("watchError").hidden=true;const value=$("watchAddress").value.trim();if(selected||connecting){$("watchError").hidden=false;set("watchError","Hãy ngắt kết nối ví hiện tại trước.");return}if(!validAddress(value)){$("watchError").hidden=false;set("watchError","Địa chỉ không hợp lệ: cần public key Solana 32 byte dạng base58.");return}watchOnly=true;address=value;accounts=[];$("watchAddress").value="";set("walletMessage","Đã hiển thị địa chỉ công khai, chưa xác minh sở hữu.");updateWallet()};
  updateWallet();
})();
