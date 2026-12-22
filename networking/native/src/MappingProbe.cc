// SPDX-License-Identifier: LGPL-3.0-or-later
// Passive observer: public MAC bearer configuration and TCP receive signal only.
#include <omnetpp.h>
#include <fstream>
#include "simu5g/stack/mac/LteMacEnb.h"
#include "inet/common/packet/Packet.h"
using namespace omnetpp;using namespace simu5g;
namespace wiclab01 {
class MappingProbe : public cSimpleModule, public cListener {
 std::ofstream tcp;
 void initialize() override {tcp.open("tcp_receive.csv");tcp<<"kind,time_s,ue,bytes\n";tcp.precision(15);auto server=getParentModule()->getSubmodule("server");
  if(par("tcp"))for(int i=1;i<=5;i++){server->getSubmodule("app",i)->subscribe("packetReceived",this);getParentModule()->getSubmodule("ue",i-1)->getSubmodule("app",1)->subscribe("packetSent",this);}
 }
 void receiveSignal(cComponent*source,simsignal_t,cObject*value,cObject*) override {
  auto pkt=check_and_cast<inet::Packet*>(value);auto module=check_and_cast<cModule*>(source);
  // TcpSinkApp signals may originate at its dynamically created non-vector thread.
  // Ascend to the subscribed app vector before using its index.
  while(module && std::string(module->getName())!="app")module=module->getParentModule();
  if(!module)throw cRuntimeError("TCP observer could not locate application parent");
  bool tx=std::string(module->getParentModule()->getName())=="ue";tcp<<(tx?"TX_APP_TCP":"RX_TCP")<<','<<simTime().dbl()<<','<<(tx?module->getParentModule()->getIndex():module->getIndex()-1)<<','<<pkt->getByteLength()<<'\n';
 }
 void finish() override {
  tcp.flush();auto bs=getParentModule()->getSubmodule("gnb");if(!bs)bs=getParentModule()->getSubmodule("eNB");
  auto mac=check_and_cast<LteMacEnb*>(bs->getSubmodule("cellularNic")->getSubmodule("mac"));
  std::ofstream meta("scheduler_path.csv");meta<<"mac_type,scheduler_ul,scheduler_dl,ul_scheduler_type,qos_profiles\n"<<mac->getNedTypeName()<<','<<mac->par("schedulingDisciplineUl").stringValue()<<','<<mac->par("schedulingDisciplineDl").stringValue()<<','<<mac->par("ulSchedulerType").stringValue()<<','<<mac->getDrbQosMap()->size()<<'\n';
  std::ofstream f("actual_bearers.csv");f<<"node_id,drb_id,lcid,lcg,rlc_mode,priority,pdb_ms,gbr,scheduler_ul,scheduler_dl,ul_scheduler_type\n";
  for(const auto& [key,p]:*mac->getDrbQosMap()){
   auto cid=mac->drbIdToLcid(key.getDrbId());auto cfg=mac->findLogicalChannelConfig(MacCid(key.getNodeId(),cid));
   f<<num(key.getNodeId())<<','<<num(key.getDrbId())<<','<<num(cid)<<','<<(cfg?(int)num(cfg->lcg):-1)<<','<<(cfg?(int)cfg->rlcMode:-1)<<','<<p.priorityLevel<<','<<p.delayBudgetMs<<','<<p.gbr<<','<<mac->par("schedulingDisciplineUl").stringValue()<<','<<mac->par("schedulingDisciplineDl").stringValue()<<','<<mac->par("ulSchedulerType").stringValue()<<'\n';
  }
 }
};Define_Module(MappingProbe);
}
