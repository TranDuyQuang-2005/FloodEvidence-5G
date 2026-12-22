// SPDX-License-Identifier: LGPL-3.0-or-later
// Research topology assembled from public Simu5G1.9 and INET4.7 modules.
// Both RATs have the same three wired hops; unlike the official NR example,
// the controlled case has one anchor UPF, without an extra intermediate UPF.
package wiclab01.scenarios;

import inet.node.contract.INetworkNode;
import wiclab01.MappingProbe;
import inet.node.inet.StandardHost;
import inet.node.inet.Router;
import inet.networklayer.configurator.ipv4.Ipv4NetworkConfigurator;
import inet.networklayer.ipv4.RoutingTableRecorder;
import simu5g.common.binder.Binder;
import simu5g.common.carrierAggregation.CarrierAggregation;
import simu5g.corenetwork.bearerConfigurator.BearerConfigurator;
import simu5g.corenetwork.coreControl.CoreControl;
import simu5g.nodes.PgwStandard;
import simu5g.nodes.Upf;
import simu5g.nodes.eNodeB;
import simu5g.nodes.gNodeB;
import simu5g.stack.phy.medium.CellularRadioMedium;

channel LabBackhaul extends ned.DatarateChannel
{
    delay = 0.2ms;
    datarate = 1Gbps;
}

network MatchedCell
{
    parameters:
        bool useNr = default(false);
        int numUe = default(1);
        string ueType = default(useNr ? "simu5g.nodes.NrUe" : "simu5g.nodes.LteUe");
        **.cellularNic.hasSdap = default(useNr);
        radioMedium.numCarriers = carrierAggregation.numComponentCarriers;
    submodules:
        mappingProbe: MappingProbe;
        routingRecorder: RoutingTableRecorder;
        configurator: Ipv4NetworkConfigurator;
        binder: Binder;
        carrierAggregation: CarrierAggregation;
        coreControl: CoreControl;
        bearerConfigurator: BearerConfigurator;
        radioMedium: CellularRadioMedium;
        server: StandardHost;
        router: Router;
        pgw: PgwStandard if !useNr;
        upf: Upf if useNr;
        eNB: eNodeB if !useNr;
        gnb: gNodeB if useNr;
        ue[numUe]: <ueType> like INetworkNode;
    connections:
        server.pppg++ <--> LabBackhaul <--> router.pppg++;
        if !useNr {
            router.pppg++ <--> LabBackhaul <--> pgw.dnPppg;
            pgw.pppg++ <--> LabBackhaul <--> eNB.ppp;
        }
        if useNr {
            router.pppg++ <--> LabBackhaul <--> upf.dnPppg;
            upf.pppg++ <--> LabBackhaul <--> gnb.ppp;
        }
}
