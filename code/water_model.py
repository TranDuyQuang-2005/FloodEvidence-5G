
"""MobileNetV3-small + FPN, same parameter layout as FloodEvidence P1_V3."""
import torch
from torch import nn
from torch.nn import functional as F
from torchvision.models import mobilenet_v3_small

class FloodFPN(nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder=mobilenet_v3_small(weights=None).features
        self.lateral=nn.ModuleList(nn.Conv2d(c,64,1) for c in (16,24,48,576))
        self.decoder=nn.Sequential(nn.Conv2d(64,64,3,padding=1,groups=64,bias=False),
                                   nn.GroupNorm(8,64),nn.ReLU(),nn.Conv2d(64,32,1),nn.ReLU(),nn.Conv2d(32,1,1))
        self.register_buffer('mean',torch.tensor([.485,.456,.406]).view(1,3,1,1))
        self.register_buffer('std',torch.tensor([.229,.224,.225]).view(1,3,1,1))
    def forward(self,x):
        size=x.shape[-2:]
        x=(x-self.mean)/self.std
        f=[]
        for index,conv in enumerate(self.encoder):
            x=conv(x)
            if index in (1,3,8,12):
                f.append(x)
        z=self.lateral[3](f[3])
        for k in (2,1,0):
            z=F.interpolate(z,size=f[k].shape[-2:],mode='bilinear',align_corners=False)+self.lateral[k](f[k])
        return F.interpolate(self.decoder(z),size=size,mode='bilinear',align_corners=False)

