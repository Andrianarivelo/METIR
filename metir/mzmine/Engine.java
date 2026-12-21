// Adapted from ModularADAPChromatogramBuilderTask and ADAPChromatogram.
// Copyright (c) 2004-2026 The mzmine Development Team. MIT, see LICENSE.txt.
package metir.lcms;

import java.util.*;

/** One run per instance. The JVM and compiled detectors are shared across runs. */
public final class Engine {
  private record Point(int scan, double mz, double intensity) {}
  private static final class Trace {
    final double low, high;
    final ArrayList<Point> points = new ArrayList<>();
    Trace(double low, double high) { this.low = low; this.high = high; }
  }

  private final List<Double> times = new ArrayList<>();
  private final ArrayList<Point> seeds = new ArrayList<>();
  private final List<double[][]> observations = new ArrayList<>();
  private final double noise, absolute, ppm, height;
  private final int scans;
  private final Detectors resolver;
  public Engine(double noise, double absolute, double ppm, double height, int scans,
                double width, double ratio, double quantile, double duration) {
    this.noise = noise;
    this.absolute = absolute;
    this.ppm = ppm;
    this.height = height;
    this.scans = scans;
    resolver = new Detectors(quantile, width, ratio, height, scans, duration);
  }

  public static double[][] detect(double[] mz, double[] intensity, boolean profile, double floor) {
    if (mz.length != intensity.length) throw new IllegalArgumentException("Unpaired m/z and intensity");
    if (profile) return Detectors.getMassValues(new Detectors.MassSpectrum(mz, intensity), floor);
    return Detectors.getMassValues(mz, intensity, floor);
  }

  public int addScan(double rt, double[] mz, double[] intensity, boolean profile) {
    int index = times.size();
    if (index > 0 && times.get(index - 1) >= rt)
      throw new IllegalArgumentException("MS1 times must increase strictly. Separate channels or mobility first.");
    times.add(rt);
    double[][] picked = detect(mz, intensity, profile, noise);
    // Points below the minimum apex can extend a trace, never start one.
    // Keep them in compact scan arrays, outside the global priority sort.
    observations.add(picked);
    for (int i=0; i<picked[0].length; i++) {
      double y = picked[1][i];
      if (y >= height && y > 0) seeds.add(new Point(index, picked[0][i], y));
    }
    return picked[0].length;
  }

  private void sortSeeds() {
    if (seeds.size() < 8192) {
      seeds.sort(Comparator.comparingDouble(Point::intensity).reversed());
      return;
    }
    // A positive finite double's bit pattern increases with its value.
    // Stable least-significant-digit passes on the complemented bytes give
    // descending order without rounding intensities or perturbing equal ties.
    Point[] src = seeds.toArray(Point[]::new), dst = new Point[src.length];
    int[] counts = new int[256];
    for (int shift = 0; shift < 64; shift += 8) {
      Arrays.fill(counts, 0);
      for (Point pt : src)
        counts[(int)(~Double.doubleToRawLongBits(pt.intensity) >>> shift) & 255]++;
      int sum = 0;
      for (int i = 0; i < counts.length; i++) {
        int n = counts[i];
        counts[i] = sum;
        sum += n;
      }
      for (Point pt : src)
        dst[counts[(int)(~Double.doubleToRawLongBits(pt.intensity) >>> shift) & 255]++] = pt;
      Point[] tmp = src;
      src = dst;
      dst = tmp;
    }
    for (int i=0; i<src.length; i++) seeds.set(i, src[i]);
  }

  public double[][] finish() {
    // ADAP assigns the strongest observation first. Each new interval is
    // clipped against its neighbours, so no established assignment can move.
    // The stable sort breaks equal intensities in original acquisition order.
    sortSeeds();
    TreeMap<Double, Trace> windows = new TreeMap<>();
    // A small direct-mapped cache avoids repeated boxed tree lookups on
    // dense traces. An entry is used only after checking BOTH exact bounds.
    Trace[] cache = new Trace[seeds.size() >= 8192 ? 65536 : 256];
    for (Point pt : seeds) {
      double mz = pt.mz;
      int slot = (int)(mz * 100) & (cache.length-1);
      Trace cached = cache[slot];
      if (cached != null && mz >= cached.low && mz < cached.high) continue;
      var left = windows.floorEntry(mz);
      if (left != null && mz < left.getValue().high) {
        cache[slot] = left.getValue();
        continue;
      }
      double tolerance = Math.max(absolute, mz / 1e6 * ppm);
      var right = windows.ceilingEntry(mz);
      double lo = left == null ? mz - tolerance : Math.max(mz - tolerance, left.getValue().high);
      double hi = right == null ? mz + tolerance : Math.min(mz + tolerance, right.getKey());
      windows.put(lo, cache[slot] = new Trace(lo, hi));
    }
    seeds.clear();
    // Replay ordered scans once, without a tree lookup per point or a second
    // per-trace sort. Sparse jumps use binary search instead of walking every
    // empty window. Fall back to the same search if a centroid goes backwards.
    Trace[] traces = windows.values().toArray(Trace[]::new);
    double[] lower = windows.keySet().stream().mapToDouble(Double::doubleValue).toArray();
    windows.clear();
    int scan = 0;
    for (double[][] picked : observations) {
      int j = -1;
      for (int i=0; i<picked[0].length; i++) {
        double mz = picked[0][i], y = picked[1][i];
        if (y <= 0) continue;
        if (j+1 < lower.length && lower[j+1] <= mz) j++;
        if ((j >= 0 && lower[j] > mz) || (j+1 < lower.length && lower[j+1] <= mz)) {
          int hit = Arrays.binarySearch(lower, mz);
          j = hit >= 0 ? hit : -hit-2;
        }
        if (j < 0 || mz >= traces[j].high) continue;
        var points = traces[j].points;
        int last = points.size()-1;
        if (last < 0 || points.get(last).scan != scan)
          points.add(new Point(scan, mz, y));
        else if (points.get(last).intensity < y)
          points.set(last, new Point(scan, mz, y));
      }
      observations.set(scan++, null);
    }
    observations.clear();
    List<double[]> features = new ArrayList<>();
    for (Trace trace : traces) {
      if (trace.points.size() >= scans) resolve(trace.points, features);
    }
    return features.toArray(double[][]::new);
  }

  private void resolve(List<Point> trace, List<double[]> result) {
    // One point per scan, with zero padding for gaps.
    int first = Math.max(0, trace.get(0).scan - 1);
    int last = Math.min(times.size() - 1, trace.get(trace.size()-1).scan + 1);
    int n = last - first + 1;
    double[] x = new double[n], y = new double[n], mz = new double[n];
    int previous = -2, continuous = 0, longest = 0;
    for (Point pt : trace) {
      if (pt.scan == previous) continue;
      continuous = previous + 1 == pt.scan ? continuous + 1 : 1;
      longest = Math.max(longest, continuous);
      previous = pt.scan;
      int i = pt.scan - first;
      y[i] = pt.intensity;
      mz[i] = pt.mz;
    }
    if (longest < scans) return;
    for (int i=0; i<n; i++) x[i] = times.get(first + i);
    // Resolve against the thresholded trace. Integrate the original values
    // within each boundary, using seconds so peak areas have intensity·s units.
    for (var range : resolver.resolve(x, resolver.chromThreshold == 0 ? y : y.clone())) {
      int a = Arrays.binarySearch(x, range.lower()), b = Arrays.binarySearch(x, range.upper());
      double area = 0, sum = 0, weight = 0;
      int apex = a;
      for (int i=a; i<=b; i++) {
        if (y[i] > y[apex]) apex = i;
        sum += y[i] * mz[i];
        weight += y[i];
        if (i > a) area += (x[i] - x[i-1]) * 30 * (y[i] + y[i-1]);
      }
      if (!(area > 0 && weight > 0)) continue;
      // Preserve every point of the resolved trace for the sample inspector.
      double[] row = new double[6 + 2 * (b-a+1)];
      row[0] = sum/weight;
      row[1] = x[apex];
      row[2] = y[apex];
      row[3] = area;
      row[4] = x[a];
      row[5] = x[b];
      for (int i=a; i<=b; i++) {
        row[6 + (i-a)*2] = x[i];
        row[7 + (i-a)*2] = y[i];
      }
      result.add(row);
    }
  }
}
