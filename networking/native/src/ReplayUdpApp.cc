// SPDX-License-Identifier: LGPL-3.0-or-later
// Workload/reliability instrumentation only; simulator reference libraries unchanged.
#include "ReplayUdpApp.h"
#include <algorithm>
#include <iomanip>
#include "inet/common/Simsignals.h"
#include "inet/common/TimeTag_m.h"
#include "inet/common/packet/chunk/BytesChunk.h"
#include "inet/networklayer/common/L3AddressTag_m.h"
#include "inet/transportlayer/common/L4PortTag_m.h"
using namespace omnetpp;using namespace inet;
namespace wiclab01 {
Define_Module(ReplayUdpApp);
static void put32(std::vector<uint8_t>&b,int o,uint32_t v){for(int i=0;i<4;i++)b[o+i]=(v>>(24-8*i))&255;}
static uint32_t get32(const std::vector<uint8_t>&b,int o){uint32_t v=0;for(int i=0;i<4;i++)v=(v<<8)|b[o+i];return v;}
static void put64(std::vector<uint8_t>&b,int o,uint64_t v){for(int i=0;i<8;i++)b[o+i]=(v>>(56-8*i))&255;}
static uint64_t get64(const std::vector<uint8_t>&b,int o){uint64_t v=0;for(int i=0;i<8;i++)v=(v<<8)|b[o+i];return v;}
ReplayUdpApp::~ReplayUdpApp(){cancelAndDelete(releaseEvent);cancelAndDelete(txEvent);cancelAndDelete(retryEvent);}
void ReplayUdpApp::log(const char*kind,unsigned ue,unsigned flow,int id,unsigned seq,unsigned bytes,unsigned attempt,simtime_t released,simtime_t tx){
 std::string k=kind;unsigned app=(k=="TXACK"||k=="RXACK")?40:(k=="TXDATA"||k=="RXDATA")?bytes+40:0;
 events<<kind<<','<<simTime().dbl()<<','<<ue<<','<<flow<<','<<id<<','<<seq<<','<<bytes<<','<<app<<','<<attempt<<','<<released.dbl()<<','<<tx.dbl()<<','<<queueBytes<<','<<queue.size()<<','<<pending.size()<<'\n';
}
void ReplayUdpApp::initialize(int stage){
 UdpBasicApp::initialize(stage);
 if(stage!=INITSTAGE_LOCAL)return;
 delaySignal=registerSignal("labOneWayDelay");releaseEvent=new cMessage("applicationRelease");txEvent=new cMessage("packetPacer");retryEvent=new cMessage("boundedRetry");
 std::string name=getFullPath();for(char&c:name)if(c=='.'||c=='['||c==']')c='_';
 events.open("events_"+name+".csv");if(!events)throw cRuntimeError("event ledger open failed");events<<"kind,time_s,ue,flow,file_id,chunk_id,useful_bytes,app_bytes,attempt,release_s,tx_s,queued_useful_bytes,queued_chunks,pending_ack_chunks\n";events.precision(15);
 if(std::string(getParentModule()->getName())=="ue"){
  std::ifstream f(par("traceFile").stdstringValue());if(!f)throw cRuntimeError("Missing replay input");int64_t ps;unsigned id,bytes;
  while(f>>ps>>id>>bytes)releases.push_back({SimTime(ps,SIMTIME_PS),id,bytes});
  for(size_t i=1;i<releases.size();i++)if(releases[i].at<releases[i-1].at)throw cRuntimeError("Unordered application trace");
  if(!releases.empty())scheduleAt(releases[0].at,releaseEvent);
  if(par("reliable")&&par("flow").intValue()==1)scheduleAt(SimTime(1.2),retryEvent);
 }
 tokens=static_cast<double>(par("bucketBytes").intValue());lastToken=0;
}
void ReplayUdpApp::wake(){if(!txEvent->isScheduled()&&!queue.empty()&&par("mode").stdstringValue()!="store")scheduleAt(std::max(simTime(),nextAllowed),txEvent);}
void ReplayUdpApp::release(){
 auto r=releases.at(releaseIndex++);unsigned flow=par("flow").intValue(),ue=getParentModule()->getIndex();unsigned count=flow?(r.bytes+1159)/1160:1;
 initialBytes+=r.bytes;releaseCount++;
 for(unsigned seq=0;seq<count;seq++){unsigned bytes=flow?std::min(1160u,r.bytes-seq*1160):r.bytes;queue.push_back({r.id,seq,count,r.bytes,bytes,0,r.at,0,false});queueBytes+=bytes;}
 log("RELEASE",ue,flow,r.id,0,r.bytes,0,r.at,0);wake();
 if(releaseIndex<releases.size())scheduleAt(releases[releaseIndex].at,releaseEvent);
}
void ReplayUdpApp::transmit(){
 unsigned flow=par("flow").intValue(),ue=getParentModule()->getIndex();
 while(!queue.empty()&&queue.front().attempt>0&&pending.find({queue.front().id,queue.front().seq})==pending.end()){queueBytes-=queue.front().bytes;queue.pop_front();}
 if(queue.empty())return;
 auto c=queue.front();std::string mode=par("mode").stdstringValue();
 if(flow&&mode=="token"){
  double rate=par("tokenRate").doubleValue();tokens=std::min(static_cast<double>(par("bucketBytes").intValue()),tokens+(simTime()-lastToken).dbl()*rate);lastToken=simTime();
  if(tokens+1e-7<c.bytes){scheduleAt(simTime()+std::max(SimTime(1,SIMTIME_PS),SimTime((c.bytes-tokens)/rate)),txEvent);return;}tokens-=c.bytes;
 }
 queue.pop_front();queueBytes-=c.bytes;c.attempt++;c.lastTx=simTime();c.queued=false;
 if(c.attempt>1)retries++;
 if(par("reliable")&&flow)pending[{c.id,c.seq}]=c;
 std::vector<uint8_t>b(40+c.bytes,0);put32(b,0,0x57494330);put32(b,4,ue);put32(b,8,flow);put32(b,12,c.id);put32(b,16,c.seq);put32(b,20,c.count);put32(b,24,c.fileBytes);put32(b,28,c.bytes);put64(b,32,simTime().inUnit(SIMTIME_PS));
 auto body=makeShared<BytesChunk>(b);body->addTag<CreationTimeTag>()->setCreationTime(c.release);
 auto pk=new Packet(flow?"image-chunk":"telemetry");pk->insertAtBack(body);
 log("TXDATA",ue,flow,c.id,c.seq,c.bytes,c.attempt,c.release,simTime());emit(packetSentSignal,pk);socket.sendTo(pk,chooseDestAddr(),destPort);numSent++;dataTx++;
 double gap=flow?(mode=="uniform"?par("fileInterval").doubleValue()/316.0:mode=="token"?0:0.0002):0;
 nextAllowed=simTime()+SimTime(gap);wake();
}
void ReplayUdpApp::retry(){
 for(auto it=pending.begin();it!=pending.end();){auto&c=it->second;
  if(!c.queued&&simTime()-c.lastTx>=SimTime(par("rto").doubleValue())){
   if(c.attempt>=par("maxAttempts").intValue()){log("RETRY_LIMIT",getParentModule()->getIndex(),1,c.id,c.seq,c.bytes,c.attempt,c.release,c.lastTx);it=pending.erase(it);continue;}
   c.queued=true;queue.push_back(c);queueBytes+=c.bytes;
  }++it;
 }
 wake();if(simTime()+SimTime(.05)<SimTime(par("horizon").doubleValue()))scheduleAt(simTime()+SimTime(.05),retryEvent);
}
void ReplayUdpApp::handleMessageWhenUp(cMessage*msg){if(msg==releaseEvent)release();else if(msg==txEvent)transmit();else if(msg==retryEvent)retry();else UdpBasicApp::handleMessageWhenUp(msg);}
void ReplayUdpApp::processPacket(Packet*pk){
 auto content=pk->peekDataAsBytes();const auto&b=content->getBytes();if(b.size()<40)throw cRuntimeError("Bad Batch01 header");
 auto magic=get32(b,0),ue=get32(b,4),flow=get32(b,8),id=get32(b,12),seq=get32(b,16),bytes=get32(b,28);simtime_t tx=SimTime((int64_t)get64(b,32),SIMTIME_PS);
 if(magic==0x57494341){if(getParentModule()->getIndex()!=(int)ue||getIndex()!=1)throw cRuntimeError("Wrong ACK endpoint");pending.erase({id,seq});log("RXACK",ue,flow,id,seq,0,0,0,tx);}
 else if(magic==0x57494330){
  if(std::string(getParentModule()->getName())!="server"||getIndex()!=(int)flow||b.size()!=bytes+40)throw cRuntimeError("Wrong DATA endpoint/accounting");
  log("RXDATA",ue,flow,id,seq,bytes,0,0,tx);emit(delaySignal,(simTime()-tx).dbl());
  if(flow&&par("reliable")){
   auto ack=b;ack.resize(40);put32(ack,0,0x57494341);put32(ack,28,0);auto a=new Packet("chunk-ack");auto ackBody=makeShared<BytesChunk>(ack);ackBody->addTag<CreationTimeTag>()->setCreationTime(simTime());a->insertAtBack(ackBody);
   auto remote=pk->getTag<L3AddressInd>()->getSrcAddress();auto port=pk->getTag<L4PortInd>()->getSrcPort();
   log("TXACK",ue,flow,id,seq,0,0,0,tx);emit(packetSentSignal,a);socket.sendTo(a,remote,port);numSent++;ackTx++;
  }
 }else throw cRuntimeError("Unknown header magic");
 UdpBasicApp::processPacket(pk);
}
void ReplayUdpApp::finish(){
 unsigned node=std::string(getParentModule()->getName())=="ue"?getParentModule()->getIndex():0xffffffff;
 log("STATE",node,par("flow").intValue(),-1,0,0,0,0,0);events.flush();
 recordScalar("applicationReleases",releaseCount);recordScalar("initialUsefulBytes",initialBytes,"B");recordScalar("dataTxPackets",dataTx);recordScalar("ackTxPackets",ackTx);recordScalar("retryPackets",retries);recordScalar("queuedUsefulBytes",queueBytes,"B");recordScalar("pendingAckChunks",pending.size());recordScalar("actualSimulationEndSeconds",simTime().dbl(),"s");recordScalar("simulationClockScaleExp",SimTime::getScaleExp());
 std::string type=getParentModule()->getNedTypeName();recordScalar("actualNrUe",type=="simu5g.nodes.NrUe");recordScalar("actualLteUe",type=="simu5g.nodes.LteUe");UdpBasicApp::finish();
}
}
