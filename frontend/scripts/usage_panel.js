(function(){
  const usagePanel = document.getElementById("usage-panel");
  if (usagePanel) {
    let usage = {};
    const rows = usagePanel.querySelectorAll("[data-provider]");
    const codex = usagePanel.querySelector("button");
    function resetIn(period, reset, firstUse){
      if (!reset) return firstUse ? "5h" : "—";
      const seconds=reset-Date.now()/1000;
      if (seconds<=0) return "—";
      const weekly=period==="7d", base=weekly?24:60;
      const units=Math.floor(seconds/(weekly?3600:60));
      if (!units) return weekly?"<1h":"<1m";
      return Math.floor(units/base)+(weekly?"d ":"h ")+(units%base)+(weekly?"h":"m");
    }
    function awaitingFirstUse(provider, period, sample){
      return provider==="claude" && period==="5h" && sample?.left===100 && sample.reset==null;
    }
    function drawUsage(){
      rows.forEach(b=>{
        const name=b.dataset.provider, windows=usage[name] || {};
        const both=name==="codex" && !!(windows["7d"] && windows["5h"]);
        const period=name==="claude" ? b.dataset.period :
          both ? (b.dataset.period || "7d") : windows["5h"] ? "5h" : "7d";
        const sample=windows[period], left=sample?.left;
        const label=!sample ? "—" : left>0 && left<1 ? "<1%" : Math.round(left)+"%";
        b.querySelector("small").textContent=period;
        b.querySelector("em").style.width=(left || 0)+"%";
        b.querySelector("b").textContent=label;
        const firstUse=awaitingFirstUse(name,period,sample);
        b.querySelector("time").textContent=resetIn(period,sample?.reset,firstUse);
        b.classList.toggle("low", !!sample && left<=15);
        if(b===codex){
          b.classList.toggle("switch", both);
          b.setAttribute("aria-disabled", String(!both));
        }
        const quota=period==="7d" ? (name==="claude" ? "Fable weekly" : "Codex weekly") :
          (name==="claude" ? "Claude shared 5-hour" : "Codex 5-hour");
        b.title=!sample ? "No recent usage data" :
          quota+" quota: "+label+" remaining"+
          (firstUse ? "\nThe 5-hour window starts with your first message." : "")+
          (sample.reset ? "\nResets at "+new Date(sample.reset*1000).toLocaleString("en-US") : "")+
          (sample.at ? "\nLast updated "+new Date(sample.at*1000).toLocaleString("en-US") : "")+
          (both ? "\nClick to switch periods" : "");
      });
    }
    const key="mdview-usage-codex";
    try{if(localStorage.getItem(key)==="5h")codex.dataset.period="5h"}catch{}
    codex.onclick=()=>{
      if(!codex.classList.contains("switch"))return;
      codex.dataset.period=codex.dataset.period==="5h"?"7d":"5h";
      try{localStorage.setItem(key,codex.dataset.period)}catch{}
      drawUsage();
    };
    window.mdviewDrawUsage = function(snapshot){
      usage = snapshot;
      drawUsage();
    };
    const cached = window.parent.mdviewWatchUsage(usagePanel.dataset.token);
    if (cached) window.mdviewDrawUsage(cached);
  }
})();
