// SPDX-License-Identifier: LGPL-3.0-or-later
#pragma once
#include "inet/applications/udpapp/UdpBasicApp.h"
#include <fstream>
#include <deque>
#include <map>
#include <vector>
namespace wiclab01 {
class ReplayUdpApp : public inet::UdpBasicApp {
  struct Chunk { unsigned id,seq,count,fileBytes,bytes,attempt=0; omnetpp::simtime_t release,lastTx; bool queued=false; };
  struct Release {omnetpp::simtime_t at;unsigned id,bytes;};
  std::vector<Release> releases;size_t releaseIndex=0;
  std::deque<Chunk> queue;
  std::map<std::pair<unsigned,unsigned>,Chunk> pending;
  omnetpp::cMessage *releaseEvent=nullptr,*txEvent=nullptr,*retryEvent=nullptr;
  std::ofstream events;
  omnetpp::simtime_t nextAllowed,lastToken;
  double tokens=0;long queueBytes=0,initialBytes=0,releaseCount=0,dataTx=0,ackTx=0,retries=0;
  omnetpp::simsignal_t delaySignal;
  void log(const char*,unsigned,unsigned,int,unsigned,unsigned,unsigned,omnetpp::simtime_t,omnetpp::simtime_t);
  void wake();void release();void transmit();void retry();
  virtual void initialize(int stage) override;
  virtual void handleMessageWhenUp(omnetpp::cMessage*) override;
  virtual void processSend() override {} // independent release and pacing events
  virtual void processPacket(inet::Packet*) override;
  virtual void finish() override;
 public: virtual ~ReplayUdpApp();
};
}
