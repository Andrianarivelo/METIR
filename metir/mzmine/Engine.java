// Adapted from ModularADAPChromatogramBuilderTask and ADAPChromatogram.
// Copyright (c) 2004-2026 The mzmine Development Team. MIT, see LICENSE.txt.
package metir.lcms;

import java.util.*;

/** One run per instance. The JVM and compiled detectors are shared across runs. */
public final class Engine {
  private record Point(int scan, double mz, double intensity) {}
  private static final class Trace {
    final double high;
    final ArrayList<Point> points = new ArrayList<>();
    Trace(double high) { this.high = high; }
  }

  private final List<Double> times = new ArrayList<>();
  private final ArrayList<Point> points = new ArrayList<>();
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
    for (int i=0; i<picked[0].length; i++) {
      if (picked[1][i] > 0) points.add(new Point(index, picked[0][i], picked[1][i]));
    }
    return picked[0].length;
  }

  public double[][] finish() {
    // ADAP assigns the strongest observation first. Never shift an established
    // tolerance window. Clip a new interval at both neighbouring intervals.
    Point[] sorted = points.toArray(Point[]::new);
    points.clear();
    Arrays.parallelSort(sorted, Comparator.comparingDouble(Point::intensity).reversed());
    TreeMap<Double, Trace> windows = new TreeMap<>();
    for (Point pt : sorted) {
      double mz = pt.mz;
      var left = windows.floorEntry(mz);
      if (left != null && mz < left.getValue().high) {
        left.getValue().points.add(pt);
      } else if (pt.intensity >= height) {
        double tolerance = Math.max(absolute, mz / 1e6 * ppm);
        var right = windows.ceilingEntry(mz);
        double lo = left == null ? mz - tolerance : Math.max(mz - tolerance, left.getValue().high);
        double hi = right == null ? mz + tolerance : Math.min(mz + tolerance, right.getKey());
        Trace trace = new Trace(hi);
        trace.points.add(pt);
        windows.put(lo, trace);
      }
    }
    List<double[]> features = new ArrayList<>();
    for (Trace trace : windows.values()) {
      if (trace.points.size() >= scans) resolve(trace.points, features);
    }
    return features.toArray(double[][]::new);
  }

  private void resolve(List<Point> trace, List<double[]> result) {
    // Stable sort preserves intensity order within a scan. Keep the highest
    // point only, as in ADAPChromatogram.addMzFeature. Pad gaps with zeroes.
    trace.sort(Comparator.comparingInt(Point::scan));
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
    for (var range : resolver.resolve(x, y.clone())) {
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
