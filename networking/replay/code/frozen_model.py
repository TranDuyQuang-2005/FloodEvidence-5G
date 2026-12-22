from common import *
import torch
from torch import nn
import torch.nn.functional as F
from torchvision.models import mobilenet_v3_small
class FloodFPN(nn.Module):
 def __init__(self,pretrained=True):
  super().__init__();base=mobilenet_v3_small(weights=None)
  if pretrained:
   original=OLD/'models/mobilenet_v3_small-047dcff4.pth';weights=original if original.exists() else R/'models/initialization/mobilenet_v3_small-047dcff4.pth'
   base.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
  self.encoder=base.features;self.lateral=nn.ModuleList(nn.Conv2d(c,64,1) for c in [16,24,48,576]);self.decoder=nn.Sequential(nn.Conv2d(64,64,3,padding=1,groups=64,bias=False),nn.GroupNorm(8,64),nn.ReLU(),nn.Conv2d(64,32,1),nn.ReLU(),nn.Conv2d(32,1,1));self.register_buffer('mean',torch.tensor([.485,.456,.406]).view(1,3,1,1));self.register_buffer('std',torch.tensor([.229,.224,.225]).view(1,3,1,1))
 def forward(self,x):
  size=x.shape[-2:];x=(x-self.mean)/self.std;features=[]
  for i,layer in enumerate(self.encoder):
   x=layer(x)
   if i in [1,3,8,12]:features.append(x)
  z=self.lateral[3](features[3])
  for i in [2,1,0]:z=F.interpolate(z,size=features[i].shape[-2:],mode='bilinear',align_corners=False)+self.lateral[i](features[i])
  return F.interpolate(self.decoder(z),size=size,mode='bilinear',align_corners=False)
def counts(pred,target):
 pred=pred.bool();target=target.bool();dims=tuple(range(1,pred.ndim));return [(pred&target).sum(dims),(pred&~target).sum(dims),(~pred&target).sum(dims),(~pred&~target).sum(dims)]
def pixel_metrics(tp,fp,fn,tn):
 positive=tp+fn;negative=fp+tn;predicted=tp+fp
 return dict(tp=int(tp),fp=int(fp),fn=int(fn),tn=int(tn),flood_iou=float(tp/(tp+fp+fn)) if positive else None,flood_dice=float(2*tp/(2*tp+fp+fn)) if positive else None,flood_precision=float(tp/predicted) if predicted else 0. if positive else None,flood_recall=float(tp/positive) if positive else None,pixel_fnr=float(fn/positive) if positive else None,pixel_fpr=float(fp/negative) if negative else None)
