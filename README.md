# video_benchmark

A collection of batch scripts for benchmarking the performance of various video encoders.

You can calculate PSNR, SSIM, and VMAF scores, export the results to CSV files, and generate plots. The scripts also support encoding speed measurements and automatic multi-pass encoding.

If you need newer versions of the encoder binaries included in this repository, you can download them from the [Build_Actions repositories](https://github.com/f11894?tab=repositories&q=Build_Actions&type=&language=&sort=).

### Usage

```console
Example: video_benchmark.bat -codec x264 -i input.y4m -o output.mp4 -cmd "--crf 23"

  -i                   input video path
  -o                   output video path
  -codec               supported encoders:
                       x264
                       x265
                       QSVEncC
                       VCEEncC
                       NVEncC
                       FFmpeg
                       libvpx
                       libaom
                       rav1e
                       SVT-HEVC
                       SVT-VP9
                       SVT-AV1
                       SVT-AV2
                       VTM
                       VVenC
                       XVC
                       AVM
  -cmd                 encoder command line
  -csvsuf              CSV file name suffix (optional)
  -encode-depth        encoding bit depth (8 or 10) (optional)
```

For more detailed instructions, refer to the preset batch files included in the repository.

Alternatively, you can simply drag and drop a video file onto a preset batch file to start encoding.

Once encoding is complete, drag and drop the `benchmark_log` folder onto `plot.bat` to generate plots.

### Calculating Average Results for Multiple Files

1. Download and extract a dataset, such as `objective-1-fast`, from [the Xiph video test sequences archive](https://media.xiph.org/video/derf/).
2. Select all the Y4M files in the `objective-1-fast` folder and encode them using any preset.
3. Once all files have been encoded, drag and drop the `objective-1-fast` folder onto `csv_ave.bat` to calculate the average results.
4. A folder named `objective-1-fast_benchmark_log` will be created inside the `objective-1-fast` folder. Drag and drop this folder onto `plot.bat` to generate plots.

### Calculating BD-Rate

1. Run `bd_rate_gui.exe`.
2. Select the parent folder containing the benchmark log folders. For example, if your folder structure looks like this, select the `LDV_test_sequence` folder:

```text
LDV_test_sequence/
├── blue_sky_1080p25_benchmark_log/
├── pedestrian_area_1080p25_benchmark_log/
├── riverbed_1080p25_benchmark_log/
├── rush_hour_1080p25_benchmark_log/
├── station2_1080p25_benchmark_log/
├── sunflower_1080p25_benchmark_log/
└── tractor_1080p25_benchmark_log/
```

3. Click **Calculate BD-Rate** to calculate the results for all encoder configuration pairs.
4. Click **Export PNG** to save the comparison images.

For more information about BD-Rate, see [this article (Japanese)](https://qiita.com/saka1_p/items/971c95049416f034342d).

### Notes

If the frame rates of the source and encoded videos do not match, quality metrics such as SSIM may produce unusually low scores.

Make sure your source videos use a constant frame rate (CFR), not a variable frame rate (VFR).
