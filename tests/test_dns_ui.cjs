const fs=require("node:fs"),vm=require("node:vm"),assert=require("node:assert/strict");
const html=fs.readFileSync(__dirname+"/../src/files/www/easy/index.html","utf8");
new vm.Script(html.split("<script>")[1].split("</script>")[0]);
function part(a,b){let i=html.indexOf(a),j=html.indexOf(b,i);assert(i>=0&&j>i);return html.slice(i,j)}
const calls=[],ctx={E:String,when:String,remember(){},draw(){},notice(){},confirm:()=>false,
 page:"dns",open:async p=>calls.push(p),get:()=>"quad9",rpc15:async(op,v)=>{calls.push([op,v.mode]);return {reserve:v}}};
vm.createContext(ctx);
vm.runInContext(part("const btn=(a,t,k=","const item=id=>")+part("let reserve15=","function dnsPanel()")+
 part("async function click(a,k){",' if(a==="dns"){dnsName=')+'}\nreserve15={mode:"off"};',ctx);
(async()=>{
 const panel=ctx.reservePanel();
 for(const k of ["split","quad9","google","off","saveReserve","refreshReserve"])assert(panel.includes(k));
 await ctx.click("saveReserve");assert.equal(calls.length,0);
 ctx.confirm=()=>true;
 await Promise.all([ctx.click("saveReserve"),ctx.click("saveReserve")]);
 await ctx.click("refreshReserve");
 assert.deepEqual(calls,[["dns_mode","quad9"],"dns"]);
 assert(ctx.reservePanel().includes('value="quad9" selected'));
 console.log("DNS mode controls and confirmation OK");
})().catch(e=>{console.error(e);process.exitCode=1});
