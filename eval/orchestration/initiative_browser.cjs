// Isolated services only. Use loopback tunnels to the test database, never the demo gateway.
const {chromium}=require("playwright-core"),fs=require("fs"),path=require("path");
const [actor,fixture,folder]=process.argv.slice(2);
if(!actor||!fixture||!folder) throw Error("Expected test actor UUID, author.json and new output directory");
const meta=JSON.parse(fs.readFileSync(fixture,"utf8"));
fs.mkdirSync(folder,{recursive:true});
(async()=>{
const browser=await chromium.launch({executablePath:process.env.EDGE_PATH,headless:true});
const page=await browser.newPage({viewport:{width:1440,height:940}});
const save=file=>fs.writeFileSync(path.join(folder,file),JSON.stringify(report,null,2));
const report={fixture:"isolated account, real classroom service",errors:[],calls:[]};

try {
page.setDefaultTimeout(55000);
page.on("pageerror",e=>{console.log(e.message);report.errors.push(e.message)});
await page.route("**/api/eduagent/**",async route=>{
 const req=route.request(), path=req.url().split("/api/eduagent")[1];
 if(path==="/account/me")return route.fulfill({json:{id:actor,name:"QA",email:"qa@example.test",avatar:null}});

 try{
 const res=await route.fetch({url:(path.startsWith("/learning-courses/")?"http://127.0.0.1:19403":"http://127.0.0.1:19404")+path,headers:{...req.headers(),"X-User-Id":actor},timeout:90000});
 if(!res.ok())report.errors.push(path+" "+res.status());if(!res.ok())console.log(path,res.status(),(await res.text()).slice(0,120));

 if(path.endsWith("/messages")){report.calls.push(req.postDataJSON().kind);const raw=await res.text();report.completed=raw.includes("event: turn.completed");report.advanced=report.advanced||raw.includes("event: scene.change")}
 await route.fulfill({response:res});
 }catch(e){console.log(e.message.slice(0,90));await route.abort().catch(()=>{})}
});
const sess=await (await page.request.post("http://127.0.0.1:19404/classrooms",{headers:{"X-User-Id":actor},data:{version_id:meta.version}})).json();
await page.goto("http://127.0.0.1:19302/learn?lang=zh-CN&session="+sess.id+"&panel=conversation");
await page.locator(".classroom-slide .slide-element").first().waitFor();
await page.waitForTimeout(800);
await page.screenshot({path:path.join(folder,"slide.png")});
report.reflow=await page.getByTestId("concept-panel").count();
report.graphic=await page.getByTestId("array-chart").count();
if(meta.mode==="ohm"){
 await page.locator(".lecture-play").click();
 await page.waitForFunction(()=>document.querySelector('audio[src*="/lectures/"]')?.currentTime>0.65);
 await page.locator(".lecture-play").click();
 report.highlight=await page.getByTestId("spoken-progress").evaluateAll(nodes=>nodes.map(n=>n.style.width));
 await page.getByText("分步板书",{exact:true}).first().click();
 const dialog=page.locator("dialog.room-board[open]");
 await dialog.getByText(/逐步讲解|Play steps/).click({timeout:90000});
 await page.waitForFunction(()=>document.querySelector('dialog.room-board input[type=range]')?.value>10);
 report.audio=true;
 await page.screenshot({path:path.join(folder,"board.png")});
 await page.goto("http://127.0.0.1:19302/learn?lang=zh-CN&version="+meta.version+"&scene="+meta.lab);
 const lab=page.getByTestId("trace-lab");
 await lab.waitFor();
 await lab.locator("#coefficient").focus();
 await page.keyboard.press("Home");
 for(let n=0;n<3;n++)await page.keyboard.press("ArrowRight");
 for(let n=0;n<3;n++)await lab.getByText("下一步",{exact:true}).click();
 report.parameter=await lab.locator("#coefficient").inputValue();
 report.points=await lab.getByTestId("curve").locator("circle").count();
 await page.screenshot({path:path.join(folder,"curve.png")});
 const reply=page.waitForResponse(r=>r.url().endsWith("/messages"));
 await lab.locator("#prediction").fill("16");
 await lab.getByText("验证预测",{exact:true}).click();
 const answer=await (await reply).text();
 report.prediction=answer.includes("event: scene.change");
 save("media.json");
 if(!report.audio||!report.prediction||report.parameter!=="4"||report.points!==3||report.errors.length)throw Error(answer.slice(-280));
 console.log(report);
 return;
}
if(!sess.initiative)throw Error("Expected a checkpoint");
await page.locator(".lecture-play").click();
const timer = setInterval(()=>page.locator('audio[src*="/lectures/"]').evaluateAll(nodes=>nodes.forEach(n=>{n.playbackRate=5})).catch(()=>{}),160);
try { await page.getByTestId("initiative").waitFor({timeout:90000}) } finally { clearInterval(timer) }
const reply=page.waitForResponse(r=>r.url().endsWith("/messages"),{timeout:110000});
await page.screenshot({path:path.join(folder,"raise.png")});
const raw = await (await reply).text();
report.speakers=(raw.match(/event: agent.action/g)||[]).length;
report.humanRequest=raw.includes("event: student.action");
report.trace=JSON.parse(raw.split("\n").find(s=>s.startsWith("data: ")).slice(6)).trace_id;
await page.waitForTimeout(900);
await page.screenshot({path:path.join(folder,"spontaneous.png")});
save("live.json");
if(!report.completed||report.humanRequest||report.speakers<2||report.errors.length)throw Error(raw.slice(-260));
await page.reload();await page.waitForTimeout(4200);
if(report.calls.length!==1)throw Error("Repeated automatic call");
report.reload=true;
save("live.json");
console.log(report);
} catch(error) {
  console.log((await page.locator('body').innerText()).slice(-380));
  save("failure.json");
  throw error;
} finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
