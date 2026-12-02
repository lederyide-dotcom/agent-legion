// 時光回放頁逐版比對（在 verify_timeline_page.py 產生的預覽頁上執行；只讀，不改資料）。
// 每一版切到 #asof-<n>，把表格每格的文字（去掉「新增／改寫」標籤與「改寫前」展開區）和
// expected.json（git show 解析結果，以同一套 marked＋DOMPurify 轉成文字）比對。
(async function () {
  const exp = await fetch("expected.json").then(r => r.json());
  function txt(s) { const d = document.createElement("div"); d.innerHTML = DOMPurify.sanitize(marked.parseInline(s)); return d.textContent; }
  const bad = [];
  let maxW = 0;
  for (let n = 0; n < exp.length; n++) {
    location.hash = "asof-" + n;
    await new Promise(r => setTimeout(r, 30));
    maxW = Math.max(maxW, document.documentElement.scrollWidth);
    const e = exp[n];
    const secs = [...document.querySelectorAll("#tl-body .tl-sec")];
    if (e === null) {  // 解析失敗的版本不能顯示任何表格
      if (secs.length || !/無法還原/.test(document.getElementById("tl-body").textContent)) bad.push([n, "failed-version"]);
      continue;
    }
    if (secs.length !== e.length) { bad.push([n, "sections", secs.length, e.length]); continue; }
    secs.forEach((s, i) => {
      if (s.querySelector("h2").textContent !== txt(e[i].title)) bad.push([n, i, "title"]);
      const trs = [...s.querySelectorAll("tbody tr")];
      if (trs.length !== e[i].rows.length) { bad.push([n, i, "rows", trs.length, e[i].rows.length]); return; }
      trs.forEach((tr, ri) => [...tr.children].forEach((td, ci) => {
        if (td.getAttribute("data-h") !== e[i].h[ci]) bad.push([n, i, ri, ci, "header"]);
        const c = td.cloneNode(true);
        c.querySelectorAll(".tag,details").forEach(x => x.remove());
        if (c.textContent !== txt(e[i].rows[ri][ci])) bad.push([n, i, ri, ci]);
      }));
    });
  }
  const result = {versions: exp.length, bad: bad.length, firstBad: bad.slice(0, 5), maxDocW: maxW, viewport: innerWidth};
  console.log(JSON.stringify(result));
  return result;
})();
