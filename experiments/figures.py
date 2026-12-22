"""Render result figures directly from the published, scoped tables."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from recount import read

OUT=Path(__file__).resolve().parents[1]/"assets/figures"

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    fig,ax=plt.subplots(figsize=(9,4.1),layout="constrained")
    high=[r for r in read("lte_nr_runtime_pairs.csv") if r["config"]=="B0/R8"]
    for i,(seed,color) in enumerate(((101,"#29755e"),(202,"#4a688f"))):
        group=sorted((r for r in high if int(r["seed"])==seed), key=lambda r:r["block_id"])
        diffs=[int(r["nr_minus_lte_timely_1000ms"]) for r in group]
        pos=range(i*11+1,i*11+11)
        ax.bar(pos,diffs,label=f"Nhóm {i+1}",color=color)
        avg=sum(diffs)/len(diffs)
        ax.hlines(avg,min(pos)-.5,max(pos)+.5,colors="#18252b",linestyles="dashed")
        ax.text(max(pos)+.35,avg+2,str(round(avg,1)).replace(".",","),ha="right")
    ax.set(xticks=[],ylim=(0,78),xlabel="20 block ghép cặp, tái sử dụng lịch nhận theo RAT",
           ylabel="NR − LTE (cặp / 300 yêu cầu)",title="Chênh lệch số bằng chứng hoàn thành trong 1 giây · Tải AI cao")
    ax.legend(frameon=False,loc="upper left")
    ax.grid(axis="y",alpha=.18)
    fig.savefig(OUT/"lte_nr.png",dpi=155,metadata={"Software":None})
    plt.close(fig)

    rows=[r for r in read("quality_compute.csv") if r["rat"]=="LTE" and r["seed"]=="101"]
    labels={"B0/R5_5":"Đầy đủ · AI 5 Hz","B0/R8":"Đầy đủ · tải AI cao","B1/R2":"Video nén"}
    fig,axes=plt.subplots(1,2,figsize=(10,4.5),sharey=True,layout="constrained")
    for ax, source in zip(axes,("09","24")):
        for r in rows:
            if f"000{source}_" not in r["source"]:
                continue
            width=float(r["h264_bytes"])/1e6
            ssim=float(r["mean_ssim"])
            completion=float(r["mean_timely_1s_fraction"])
            key=r["config"]
            symbol={"B0/R8":"o","B0/R5_5":"x","B1/R2":"s"}[key]
            # Keep the two modes at their true position. The marker shape distinguishes overlap.
            ax.scatter(width,ssim,s=55+120*completion,marker=symbol,alpha=.78,label=labels[key])
        ax.set(xlabel="Dung lượng H.264 (MB)",title=f"Nguồn {source}",
               ylim=(.68,1.03),xlim=(0,7.4))
        ax.grid(alpha=.22)
    axes[0].set_ylabel("SSIM trung bình")
    axes[0].legend(frameon=False,loc="upper left",fontsize=8)
    fig.suptitle("Phát lại LTE nhóm 101 · Cỡ điểm theo tỷ lệ bằng chứng trong 1 giây", fontsize=12)
    fig.savefig(OUT/"quality_latency.png",dpi=155,metadata={"Software":None})
    plt.close(fig)

if __name__=="__main__":
    main()


