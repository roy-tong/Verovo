"""Plot the pre-specified FiQA menu and backend contrasts under two routers."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager


def draw(small, large, output):
    if (font:=Path('/System/Library/Fonts/STHeiti Light.ttc')).exists():
        font_manager.fontManager.addfont(font)
        plt.rcParams['font.family']=font_manager.FontProperties(fname=font).get_name()
    else:
        plt.rcParams['font.family']=['Noto Sans CJK SC','Microsoft YaHei','sans-serif']
    plt.rcParams.update({'font.size':11,'axes.unicode_minus':False})
    fig,axes=plt.subplots(1,2,figsize=(9,2.75),sharex=True,sharey=True)
    fig.subplots_adjust(left=0.085,right=.97,top=.74,bottom=.25,wspace=.25)
    for ax,(title,sub) in zip(axes,[('开放菜单 · 48 道题',''),('固定菜单，替换后台 · 96 道题','等长菜单复验')]):
        ax.set_title(title,loc='left',fontsize=13,pad=11)
        ax.axvline(0,linewidth=1,color='#71818b',linestyle='--',zorder=1)
        ax.grid(axis='x',color='#dde2e6',linewidth=.7)
        for j,(root,color) in enumerate([(small,'#245379'),(large,'#99502f')]):
            vals=json.loads((root/sub/'summary.json').read_text())['paired_comparisons'][0]
            mid=100*vals['difference']
            low,high=(100*x for x in vals['paired_bootstrap_95'])
            ax.hlines(j,low,high,linewidth=2.2,color=color,zorder=3)
            ax.plot(mid,j,'o',markersize=6,color=color,zorder=4)
            ax.annotate(f'{mid:+.1f}',(mid,j),xytext=(1,8),textcoords='offset points',ha='center',color=color,fontsize=10)
        ax.set(yticks=[0,1],yticklabels=['0.5B','7B'],ylim=(1.58,-.54),
               xlim=(-14,36),xticks=[-10,0,10,20,30],xlabel='前五篇命中率之差（百分点）')
        ax.spines[['top','right','left']].set_visible(False)
        ax.spines['bottom'].set_color('#a7afb5')
        ax.tick_params(axis='y',length=0,pad=6,labelleft=True)
    fig.savefig(output,dpi=200,facecolor='white')
    plt.close(fig)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('small','large','output'):parser.add_argument(name,type=Path)
    a=parser.parse_args()
    draw(a.small,a.large,a.output)
