package wiclab01;
import inet.applications.udpapp.UdpBasicApp;
simple ReplayUdpApp extends UdpBasicApp {
 parameters:
  @class("wiclab01::ReplayUdpApp");
  int flow = default(0);
  string traceFile = default("");
  string mode = default("burst");
  bool reliable = default(false);
  double fileInterval @unit(s) = default(1s);
  double tokenRate @unit(Bps) = default(365859Bps);
  int bucketBytes @unit(B) = default(4640B);
  double rto @unit(s) = default(0.2s);
  int maxAttempts = default(3);
  double horizon @unit(s) = default(10s);
  int fileBytes @unit(B) = default(365859B);
  int chunkPayloadBytes @unit(B) = default(1160B);
  double chunkInterval @unit(s) = default(0.0002s);
  messageLength = default(200B);
  destPort = default(3000);
  sendInterval = default(0.02s);
  @signal[labOneWayDelay](type=double);
  @statistic[labOneWayDelay](unit=s; record=stats,vector; interpolationmode=none);
}
