import numpy as np
import matplotlib.pyplot as plt
import glob
import sys
import re
import os
from matplotlib import rcParams
import matplotlib.ticker
from scipy.interpolate import PchipInterpolator
from adjustText import adjust_text

rcParams['font.family'] = 'sans-serif'
rcParams['font.sans-serif'] = ['Meiryo', 'Yu Gothic', 'DejaVu Sans']
os.chdir(sys.argv[1])
input = os.path.basename(sys.argv[1])
input = input.replace('_benchmark_log','')
BitDepth_array = ['8bit', '10bit', 'Unspecified']
markers = [ 'o', 'v', '^', '<', '>' , 's', 'D', 'd', 'p', '*', 'h', 'H', '+', 'x', '|', '_' , '.', ',', '8', '1', '2', '3', '4' ]
metric_array = ['PSNR_Y', 'PSNR_Average', 'SSIM_Y', 'SSIM_All', 'VMAF', 'XPSNR_Y', 'SSIMULACRA2', 'CVVDP', 'fps' , 'Sec']

for BitDepth in BitDepth_array:
   row = 2
   for metric in metric_array:
      csv_list = glob.glob('*_'  + '(' + BitDepth + ').csv')
      plt.figure(figsize=(12, 8))
      csvFileExist = False
      MNum = 0
      x_label = []
      y_label = []
      for csv_name in csv_list:
          csvFileExist = True
          codec_name = csv_name
          codec_name = csv_name.replace(input,'')
          codec_name = re.sub('_' + '(.+)' + '_'  + '\\(' + BitDepth + '\\)\\.csv','\\\\1',codec_name)
          data = np.loadtxt(csv_name ,comments='#' ,dtype='float' ,delimiter=',',  skiprows=1, usecols=(1,2,3,4,5,6,7,8,9,10,11,12), encoding='utf-8')
          x_txt = data[:,0]
          y_txt = data[:,row]

          # PCHIP requires strictly increasing x values. Sort the samples and
          # average y values when multiple rows have the same bitrate.
          valid = np.isfinite(x_txt) & np.isfinite(y_txt)
          x = x_txt[valid]
          y = y_txt[valid]
          if len(x) > 0:
              x_unique, inverse = np.unique(x, return_inverse=True)
              y_sum = np.zeros(len(x_unique), dtype=float)
              y_count = np.zeros(len(x_unique), dtype=int)
              np.add.at(y_sum, inverse, y)
              np.add.at(y_count, inverse, 1)
              y_unique = y_sum / y_count

              if len(x_unique) >= 2:
                  x_smooth = np.linspace(x_unique[0], x_unique[-1], 300)
                  y_smooth = PchipInterpolator(x_unique, y_unique)(x_smooth)
                  line, = plt.plot(x_smooth, y_smooth, label=codec_name)
                  plt.plot(x_unique, y_unique, linestyle='None',
                           marker=markers[MNum], color=line.get_color(),
                           label='_nolegend_')
              else:
                  plt.plot(x_unique, y_unique, label=codec_name,
                           marker=markers[MNum])

          x_label.extend(x_txt)
          y_label.extend(y_txt)
          MNum = MNum + 1
      if csvFileExist:
          plt.title(input)
          plt.xlabel("bitrate(kbps)")
          if metric == 'PSNR_Y' or metric == 'PSNR_Average':
             plt.ylabel(metric + ' (dB)')
          else:
             if metric == 'Sec':
                plt.ylabel('Elapsed Time (sec)')
             else:
                plt.ylabel(metric)
          plt.grid(True,linestyle='dashed')
          if metric == 'fps' or metric == 'Sec':
              plt.legend(bbox_to_anchor=(1.01, 1), loc='upper left', borderaxespad=0)
              plt.yscale('log')
              plt.gca().yaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
              texts = [plt.text(x_label[i], y_label[i], (f'{y_label[i]:.3f}'), ha='center', va='center') for i in range(len(x_label))]
              adjust_text(texts, arrowprops=dict(arrowstyle='->', color='red'))
              plt.savefig(input + '_' +  metric + '(' + BitDepth + ')'  + '_log_Graph.png' ,  bbox_inches='tight')
              plt.yscale('linear')
              plt.savefig(input + '_' +  metric + '(' + BitDepth + ')'  + '_Graph.png' ,  bbox_inches='tight')
          else:
              plt.legend(loc='lower right')
              plt.savefig(input + '_' +  metric + '(' + BitDepth + ')'  + '_Graph.png' ,  bbox_inches='tight')
      plt.close()
      row = row + 1
