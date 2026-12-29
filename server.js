import express from 'express';
import multer from 'multer';
import bcrypt from 'bcryptjs';
import jwt from 'jsonwebtoken';
import helmet from 'helmet';
import cors from 'cors';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.join(root, 'data');
const uploadDir = path.join(dataDir, 'uploads');
const storeFile = path.join(dataDir, 'store.json');
const port = Number(process.env.PORT || 8787);
const secret = process.env.AEGIS_JWT_SECRET || 'change-this-secret-before-production';
if (process.env.NODE_ENV === 'production' && !process.env.AEGIS_JWT_SECRET) throw new Error('AEGIS_JWT_SECRET is required in production.');
fs.mkdirSync(uploadDir, { recursive: true });
const seed = { users: [], invoices: [
  { id:'INV-2026-0018', supplier:'Northstar Systems Ltd', amount:'€24,680.00', due:'18 Jan 2027', beneficiary:'Northstar Systems Ltd', status:'Processed', confidence:'98%', filename:'northstar-invoice.pdf', warnings:[], createdAt:'2026-12-25T14:32:00.000Z', updatedAt:'2026-12-25T14:32:00.000Z' },
  { id:'INV-2026-0017', supplier:'Asteria Cloud Services', amount:'€8,420.50', due:'09 Jan 2027', beneficiary:null, status:'Processing', confidence:'Pending', filename:'asteria-invoice.pdf', warnings:['Beneficiary is not available yet'], createdAt:'2026-12-25T14:18:00.000Z', updatedAt:'2026-12-25T14:18:00.000Z' },
  { id:'INV-2026-0016', supplier:'Meridian Components', amount:'€12,105.00', due:'03 Jan 2027', beneficiary:'Meridian Components', status:'Needs review', confidence:'71%', filename:'meridian-invoice.pdf', warnings:['Conflicting due date values detected'], createdAt:'2026-12-25T13:56:00.000Z', updatedAt:'2026-12-25T13:56:00.000Z' },
  { id:'INV-2026-0015', supplier:'Helix Logistics', amount:'€4,920.00', due:'28 Dec 2026', beneficiary:null, status:'Failed', confidence:'—', filename:'helix-attachment.bin', warnings:['Unsupported attachment format'], createdAt:'2026-12-25T13:20:00.000Z', updatedAt:'2026-12-25T13:20:00.000Z' }
], activities: [
  { time:'2026-12-25T14:32:00.000Z', event:'Extraction completed', detail:'INV-2026-0018 · 98% confidence', kind:'success' },
  { time:'2026-12-25T14:18:00.000Z', event:'Agent processing started', detail:'INV-2026-0017 · awaiting result', kind:'pending' },
  { time:'2026-12-25T13:56:00.000Z', event:'Review required', detail:'INV-2026-0016 · conflicting due date', kind:'warning' },
  { time:'2026-12-25T13:20:00.000Z', event:'Processing failed', detail:'INV-2026-0015 · unsupported attachment', kind:'error' },
  { time:'2026-12-25T12:44:00.000Z', event:'Invoice uploaded', detail:'INV-2026-0014 · PDF received', kind:'neutral' }
], settings: { workspaceName:'AEGIS', environment:'Production-ready local deployment' } };
if (!fs.existsSync(storeFile)) fs.writeFileSync(storeFile, JSON.stringify(seed, null, 2));
const readStore=()=>JSON.parse(fs.readFileSync(storeFile,'utf8')); const writeStore=data=>fs.writeFileSync(storeFile,JSON.stringify(data,null,2)); const now=()=>new Date().toISOString();
const publicUser=user=>user&&({id:user.id,email:user.email,name:user.name}); const tokenFor=user=>jwt.sign({sub:user.id,email:user.email},secret,{expiresIn:'12h'});
const recordActivity=(store,event,detail,kind='neutral')=>{store.activities.unshift({time:now(),event,detail,kind});store.activities=store.activities.slice(0,100)};
// --- AI/ML invoice agent integration (ai_agent service) ---
const aiAgentUrl=process.env.AI_AGENT_URL||'http://127.0.0.1:8790';
const aiAgentTimeoutMs=Number(process.env.AI_AGENT_TIMEOUT_MS||30000);
const mimeFor=name=>({'.pdf':'application/pdf','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg'})[path.extname(name||'').toLowerCase()]||'application/octet-stream';
function applyAgentResult(store,invoice,result,failure){
  const fields=(result&&result.extracted_data)||{};
  const val=name=>fields[name]&&fields[name].status==='extracted'?fields[name].value:null;
  const original=name=>fields[name]&&fields[name].status==='extracted'?(fields[name].original_value??String(fields[name].value)):null;
  // Never invent values: missing or conflicting agent fields stay empty.
  invoice.supplier=val('supplier')??'Not extracted';
  invoice.beneficiary=val('beneficiary');
  invoice.amount=original('amount');
  invoice.currency=val('currency');
  invoice.due=original('due_date');
  invoice.updatedAt=now();
  if(!result||result.status==='failed'){
    const error=failure?{code:'agent_unreachable',message:failure.message}:((result&&result.error)||{code:'agent_failed',message:'The AI agent did not return a result.'});
    invoice.status='Failed';
    invoice.agent_status='failed';
    invoice.confidence='—';
    invoice.proposed_action=null;
    invoice.extracted_data=result?result.extracted_data:null;
    invoice.agent_result=result||null;
    invoice.agent_error=error;
    invoice.warnings=[...(result&&result.warnings?result.warnings.map(w=>w.message):[]),`${error.code}: ${error.message}`];
    recordActivity(store,'Processing failed',`${invoice.id} · ${error.code}`,'error');
    return;
  }
  invoice.status=result.status==='success'?'Processed':'Needs review';
  invoice.agent_status=result.status;
  invoice.agent_error=null;
  invoice.confidence=result.processing&&result.processing.ocr_confidence!=null?`${Math.round(result.processing.ocr_confidence*100)}%`:'Not scored';
  invoice.warnings=(result.warnings||[]).map(w=>w.message);
  invoice.proposed_action=result.proposed_action||null;
  invoice.extracted_data=result.extracted_data;
  invoice.agent_result=result;
  recordActivity(store,result.status==='success'?'Extraction completed':'Review required',`${invoice.id} · ${invoice.warnings.length?invoice.warnings.length+' warning(s)':'no warnings'}`);
}
async function processInvoice(id){
  const start=readStore();const current=start.invoices.find(x=>x.id===id);if(!current)return;
  current.status='Processing';current.warnings=[];current.agent_error=null;current.updatedAt=now();
  recordActivity(start,'Agent processing started',`${id} · extraction running`,'pending');writeStore(start);
  let result=null,failure=null;
  try{
    if(!current.filePath)throw new Error('No stored file is linked to this invoice.');
    const buffer=await fs.promises.readFile(path.join(uploadDir,current.filePath));
    const form=new FormData();
    form.append('file',new Blob([buffer],{type:mimeFor(current.filename)}),current.filename||'invoice');
    form.append('invoice_id',id);
    if(process.env.AI_EXPECTED_BENEFICIARY)form.append('expected_beneficiary',process.env.AI_EXPECTED_BENEFICIARY);
    const response=await fetch(`${aiAgentUrl}/extract`,{method:'POST',body:form,signal:AbortSignal.timeout(aiAgentTimeoutMs)});
    const payload=await response.json().catch(()=>({}));
    if(!response.ok)throw new Error(payload.error&&payload.error.message?payload.error.message:`AI agent responded with HTTP ${response.status}.`);
    result=payload;
  }catch(error){
    failure=error&&error.name==='TimeoutError'?new Error(`AI agent did not respond within ${aiAgentTimeoutMs} ms.`):error;
  }
  const store=readStore();const invoice=store.invoices.find(x=>x.id===id);if(!invoice)return;
  applyAgentResult(store,invoice,result,failure);
  writeStore(store);
}
const app=express();app.disable('x-powered-by');app.use(helmet({contentSecurityPolicy:false}));app.use(cors({origin:true,credentials:true}));app.use(express.json({limit:'1mb'}));
app.use((req,res,next)=>{res.cookie=(name,value,options={})=>{const parts=[`${name}=${encodeURIComponent(value)}`,'Path=/','HttpOnly','SameSite=Lax'];if(options.maxAge)parts.push(`Max-Age=${Math.floor(options.maxAge/1000)}`);res.setHeader('Set-Cookie',parts.join('; '))};req.cookies=Object.fromEntries((req.headers.cookie||'').split(';').filter(Boolean).map(x=>{const i=x.indexOf('=');return[x.slice(0,i).trim(),decodeURIComponent(x.slice(i+1))]}));next()});
const upload=multer({storage:multer.diskStorage({destination:uploadDir,filename:(req,file,cb)=>cb(null,`${crypto.randomUUID()}${path.extname(file.originalname).toLowerCase()}`)}),limits:{fileSize:10*1024*1024},fileFilter:(req,file,cb)=>cb(null,['application/pdf','image/png','image/jpeg'].includes(file.mimetype))});
app.get('/api/health',(req,res)=>res.json({ok:true,service:'aegis'}));
app.post('/api/auth/register',async(req,res)=>{const {email,password,name}=req.body||{};if(!email||!password||password.length<8)return res.status(400).json({error:'Email and password of at least 8 characters are required.'});const store=readStore();if(store.users.some(x=>x.email.toLowerCase()===email.toLowerCase()))return res.status(409).json({error:'An account with that email already exists.'});const user={id:crypto.randomUUID(),email:email.toLowerCase(),name:name||email.split('@')[0],passwordHash:await bcrypt.hash(password,12),createdAt:now()};store.users.push(user);writeStore(store);res.cookie('aegis_token',tokenFor(user),{maxAge:43200000});res.status(201).json({user:publicUser(user)})});
app.post('/api/auth/login',async(req,res)=>{const {email,password}=req.body||{};const store=readStore();const user=store.users.find(x=>x.email===String(email||'').toLowerCase());if(!user||!(await bcrypt.compare(password||'',user.passwordHash)))return res.status(401).json({error:'Invalid email or password.'});res.cookie('aegis_token',tokenFor(user),{maxAge:43200000});res.json({user:publicUser(user)})});
app.post('/api/auth/logout',(req,res)=>{res.cookie('aegis_token','',{maxAge:0});res.status(204).end()});
app.get('/api/dashboard',(req,res)=>{const store=readStore();res.json({metrics:{total:store.invoices.length,successful:store.invoices.filter(x=>x.status==='Processed').length,failed:store.invoices.filter(x=>x.status==='Failed').length,pending:store.invoices.filter(x=>['Uploaded','Processing'].includes(x.status)).length},recentActivity:store.activities.slice(0,5)})});
app.get('/api/invoices',(req,res)=>{const store=readStore();const q=String(req.query.search||'').toLowerCase();res.json({invoices:store.invoices.filter(x=>!q||`${x.id} ${x.supplier}`.toLowerCase().includes(q))})});
app.get('/api/invoices/:id',(req,res)=>{const item=readStore().invoices.find(x=>x.id===req.params.id);if(!item)return res.status(404).json({error:'Invoice not found.'});res.json({invoice:item})});
app.post('/api/invoices',upload.single('invoice'),(req,res)=>{if(!req.file)return res.status(400).json({error:'Upload a PDF, PNG, or JPG invoice up to 10 MB.'});const store=readStore();const id=`INV-${new Date().getFullYear()}-${String(store.invoices.length+1).padStart(4,'0')}`;const item={id,supplier:'Awaiting extraction',amount:null,due:null,beneficiary:null,status:'Uploaded',confidence:'Pending',filename:req.file.originalname,warnings:[],createdAt:now(),updatedAt:now(),filePath:req.file.filename};store.invoices.unshift(item);recordActivity(store,'Invoice uploaded',`${id} · ${req.file.originalname}`,'neutral');writeStore(store);processInvoice(id);res.status(201).json({invoice:item})});
app.post('/api/invoices/:id/retry',(req,res)=>{const store=readStore();const item=store.invoices.find(x=>x.id===req.params.id);if(!item)return res.status(404).json({error:'Invoice not found.'});item.status='Uploaded';item.updatedAt=now();recordActivity(store,'Processing retry requested',`${item.id} · retry queued`,'pending');writeStore(store);processInvoice(item.id);res.json({invoice:item})});
app.delete('/api/invoices/:id',(req,res)=>{const store=readStore();const index=store.invoices.findIndex(x=>x.id===req.params.id);if(index<0)return res.status(404).json({error:'Invoice not found.'});const [item]=store.invoices.splice(index,1);if(item.filePath)fs.rmSync(path.join(uploadDir,item.filePath),{force:true});recordActivity(store,'Invoice deleted',`${item.id} · record removed`,'neutral');writeStore(store);res.status(204).end()});
app.get('/api/activity',(req,res)=>res.json({activities:readStore().activities}));app.get('/api/settings',(req,res)=>res.json({settings:readStore().settings}));app.put('/api/settings',(req,res)=>{const store=readStore();store.settings={...store.settings,...req.body};writeStore(store);res.json({settings:store.settings})});
const dist=path.join(root,'dist');if(fs.existsSync(dist)){app.use(express.static(dist));app.use((req,res)=>res.sendFile(path.join(dist,'index.html')))}app.listen(port,()=>console.log(`AEGIS server listening on http://localhost:${port}`));
