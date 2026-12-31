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
const report={fixture:"isolated account, real classroom service",errors:[]};
let room;
try {
page.setDefaultTimeout(55000);
page.on("pageerror",e=>{console.log(e.message);report.errors.push(e.message)});
await page.route("**/api/eduagent/**",async route=>{
 const req=route.request(), path=req.url().split("/api/eduagent")[1];
 if(path==="/account/me")return route.fulfill({json:{id:actor,name:"QA",email:"qa@example.test",avatar:null}});

 try{
 const res=await route.fetch({url:(path.startsWith("/learning-courses/")?"http://127.0.0.1:19403":"http://127.0.0.1:19404")+path,headers:{...req.headers(),"X-User-Id":actor},timeout:90000});
 if(!res.ok())report.errors.push(path+" "+res.status());if(!res.ok())console.log(path,res.status(),(await res.text()).slice(0,120));
 if(path.endsWith("/navigation"))room=(await res.json()).session;
 if(path.endsWith("/messages")){const raw=await res.text();report.completed=raw.includes("event: turn.completed");report.advanced=report.advanced||raw.includes("event: scene.change")}
 await route.fulfill({response:res});
 }catch(e){console.log(e.message.slice(0,90));await route.abort().catch(()=>{})}
});
const url="http://127.0.0.1:19302/learn?lang=zh-CN&version="+meta.version;
const ask=async(text)=>{
 const input=page.locator("#classroom-sidebar-composer input");
 await input.fill(text);
 const reply=page.waitForResponse(r=>r.url().endsWith("/messages"),{timeout:90000});
 await input.press("Enter"); const r=await reply;const raw=await r.text();
 if(!raw.includes("event: turn.completed"))throw Error(raw.slice(-190));
 return raw;
}
const sess=await (await page.request.post("http://127.0.0.1:19404/classrooms",{headers:{"X-User-Id":actor},data:{version_id:meta.version}})).json();
await page.goto("http://127.0.0.1:19302/learn?lang=zh-CN&session="+sess.id+"&panel=conversation");
await page.locator(".classroom-slide .slide-element").first().waitFor();
await page.waitForTimeout(800);
await page.screenshot({path:path.join(folder,"slide.png")});
const raw=await ask("请安排两位同学辩论数组求和初值可不可以忽略，再由老师总结。");
await page.waitForTimeout(1000);
report.speakers=(raw.match(/event: agent.action/g)||[]).length;
await page.screenshot({path:path.join(folder,"team.png")});
await ask("请在白板上画出循环求和的流程，以具体数组为例。");
const dialog=page.locator("dialog.room-board[open]");
await dialog.waitFor({timeout:12000});report.board=true;
await dialog.getByText(/逐步讲解|Play steps/).click();
await page.waitForFunction(()=>document.querySelector("dialog.room-board audio")?.currentTime>0.1,null,{timeout:28000});report.audio=true;
await dialog.getByText(/查看全部|Show all/).click();
await page.waitForTimeout(400);await page.screenshot({path:path.join(folder,"board.png")});
if (report.speakers < 2 || report.errors.length) throw Error("Missing discussion or UI error");
save("team.json");
report.advanced=false;
await page.goto(url+"&scene="+meta.lab+"&panel=conversation");
const lab=page.getByTestId("trace-lab");await lab.waitFor();
await lab.getByText(/下一步|^Step$/).first().click();
await lab.getByText(/上一步|^Back$/).click();
await ask("请直接把当前实验切换到第 3 步，讲一下这个状态。");
await page.waitForTimeout(1100);
report.seek=await lab.locator("input[type=range]").inputValue();console.log("seek",report.seek);
await page.screenshot({path:path.join(folder,"lab.png")});
const f=room.scene.payload.state_contract.frames;
await lab.locator("#prediction").fill(String(f[Number(report.seek)].value));await lab.locator("button").last().click();
await lab.waitFor({state:"detached"});
await page.goto(url+"&scene="+meta.project);
await page.getByText(/审阅计划|^Plan$/).first().waitFor();
const plan=page.getByRole("textbox",{name:/我的实施方案|My plan/});
await plan.fill("从零开始累加，每次读取一个元素，最后用空数组验收。");
await page.getByText(/审阅计划|^Plan$/).first().click();
await page.locator("[data-speaker]").filter({hasText:/规划师|Planner/}).last().waitFor({timeout:90000});
report.planner=true;
await page.waitForTimeout(1200);await page.screenshot({path:path.join(folder,"coach.png")});
await page.reload();await plan.waitFor();report.saved=(await plan.inputValue()).includes("空数组");
await page.screenshot({path:path.join(folder,"project.png")});

if(report.seek!=="3" || !report.advanced || !report.saved || report.errors.length) throw Error("Classroom flow incomplete");
save("browser.json");
} catch(error) {
  save("failure.json");
  throw error;
} finally {
  await browser.close();
}
})().catch(e=>{console.error(e);process.exitCode=1});
