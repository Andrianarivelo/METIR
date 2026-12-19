/*
 * Copyright (c) 2004-2026 The mzmine Development Team
 *
 * Permission is hereby granted, free of charge, to any person
 * obtaining a copy of this software and associated documentation
 * files (the "Software"), to deal in the Software without
 * restriction, including without limitation the rights to use,
 * copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the
 * Software is furnished to do so, subject to the following
 * conditions:
 *
 * The above copyright notice and this permission notice shall be
 * included in all copies or substantial portions of the Software.
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
 * EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
 * OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
 * NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT
 * HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
 * WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
 * FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
 * OTHER DEALINGS IN THE SOFTWARE.
 */

// Adapted for METIR from mzmine-community v4.11.15. See docs/MZMINE.md.
// Kept as Java to execute the original detection and resolver code in-process.
// Only the small array, interval and spectrum adapters below replace dependencies.
package metir.lcms;

import java.util.*;

final class Detectors {
  static final class DoubleArrayList {
    private double[] array;
    private int size;
    DoubleArrayList(int n) { array = new double[n]; }
    void add(double d) {
      if (size == array.length) array = Arrays.copyOf(array, size * 2 + 1);
      array[size++] = d;
    }
    double[] toDoubleArray() { return Arrays.copyOf(array, size); }
  }
  record MassSpectrum(double[] mz, double[] intensity) {
    double getMzValue(int i) { return mz[i]; }
    double getIntensityValue(int i) { return intensity[i]; }
    int getNumberOfDataPoints() { return mz.length; }
  }

  // CentroidMassDetector
  public static double[][] getMassValues(double[] mzs, double[] intensities, double noiseLevel) {
    assert mzs.length == intensities.length;

    // use number of centroid signals as base array list capacity
    final int points = mzs.length;
    // lists of primitive doubles
    DoubleArrayList pickedMZs = new DoubleArrayList(points);
    DoubleArrayList pickedIntensities = new DoubleArrayList(points);

    // Find possible mzPeaks
    for (int i = 0; i < points; i++) {
      // Is intensity above the noise level?
      if (intensities[i] >= noiseLevel) {
        // Yes, then mark this index as mzPeak
        pickedMZs.add(mzs[i]);
        pickedIntensities.add(intensities[i]);
      }
    }
    return new double[][]{pickedMZs.toDoubleArray(), pickedIntensities.toDoubleArray()};
  }
  // ExactMassDetector, including its FWHM interpolation and fallback.
  public static double[][] getMassValues(MassSpectrum spectrum, double noiseLevel) {
    // lists of primitive doubles
    DoubleArrayList mzs = new DoubleArrayList(128);
    DoubleArrayList intensities = new DoubleArrayList(128);

    // First get all candidate peaks (local maximum)
    int localMaximumIndex = 0;
    ArrayList<Integer> rangeDataPoints = new ArrayList<>();

    boolean ascending = true;

    // Iterate through all data points
    for (int i = 0; i < spectrum.getNumberOfDataPoints() - 1; i++) {
      double intensity = spectrum.getIntensityValue(i);
      double nextIntensity = spectrum.getIntensityValue(i + 1);

      boolean nextIsBigger = nextIntensity > intensity;
      boolean nextIsZero = Double.compare(nextIntensity, 0d) == 0;
      boolean currentIsZero = Double.compare(intensity, 0d) == 0;

      // Ignore zero intensity regions
      if (currentIsZero) {
        continue;
      }

      // Add current (non-zero) data point to the current m/z peak
      rangeDataPoints.add(i);

      // Check for local maximum
      if (ascending && (!nextIsBigger)) {
        localMaximumIndex = i;
        ascending = false;
        continue;
      }

      // Check for the end of the peak
      if ((!ascending) && (nextIsBigger || nextIsZero)) {

        // Calculate the exact mass
        double exactMz = calculateExactMass(spectrum, localMaximumIndex, rangeDataPoints);

        // Add the m/z peak if it is above the noise level or m/z value corresponds to isotope mass
        if (spectrum.getIntensityValue(localMaximumIndex) > noiseLevel) {
          // Add data point to lists
          mzs.add(exactMz);
          intensities.add(spectrum.getIntensityValue(localMaximumIndex));
        }

        // Reset and start with new peak
        ascending = true;
        rangeDataPoints.clear();
      }
    }

    // Return an array of detected MzPeaks sorted by MZ
    return new double[][]{mzs.toDoubleArray(), intensities.toDoubleArray()};
  }
  private static double calculateExactMass(MassSpectrum spectrum, int topIndex,
      List<Integer> rangeDataPoints) {

    /*
     * According with the FWHM concept, the exact mass of this peak is the half point of FWHM. In
     * order to get the points in the curve that define the FWHM, we use the linear equation.
     *
     * First we look for, in left side of the peak, 2 data points together that have an intensity
     * less (first data point) and bigger (second data point) than half of total intensity. Then we
     * calculate the slope of the line defined by this two data points. At least, we calculate the
     * point in this line that has an intensity equal to the half of total intensity
     *
     * We repeat the same process in the right side.
     */

    double xRight = -1, xLeft = -1;
    double halfIntensity = spectrum.getIntensityValue(topIndex) / 2;

    for (int i = 0; i < rangeDataPoints.size() - 1; i++) {

      // Left side of the curve
      if ((spectrum.getIntensityValue(rangeDataPoints.get(i)) <= halfIntensity) && (
          spectrum.getMzValue(rangeDataPoints.get(i)) < spectrum.getMzValue(topIndex)) && (
          spectrum.getIntensityValue(rangeDataPoints.get(i + 1)) >= halfIntensity)) {

        // First point with intensity just less than half of total
        // intensity
        double leftY1 = spectrum.getIntensityValue(rangeDataPoints.get(i));
        double leftX1 = spectrum.getMzValue(rangeDataPoints.get(i));

        // Second point with intensity just bigger than half of total
        // intensity
        double leftY2 = spectrum.getIntensityValue(rangeDataPoints.get(i + 1));
        double leftX2 = spectrum.getMzValue(rangeDataPoints.get(i + 1));

        // We calculate the slope with formula m = Y1 - Y2 / X1 - X2
        double mLeft = (leftY1 - leftY2) / (leftX1 - leftX2);

        if (mLeft == 0.0) {
          // If slope is zero, we calculate the desired point as the
          // middle point
          xLeft = (leftX1 + leftX2) / 2;
        } else {
          // We calculate the desired point (at half intensity) with
          // the linear equation
          // X = X1 + [(Y - Y1) / m ]
          // where Y = half of total intensity
          xLeft = leftX1 + (((halfIntensity) - leftY1) / mLeft);
        }
        continue;
      }

      // Right side of the curve
      if ((spectrum.getIntensityValue(rangeDataPoints.get(i)) >= halfIntensity) && (
          spectrum.getMzValue(rangeDataPoints.get(i)) > spectrum.getMzValue(topIndex)) && (
          spectrum.getIntensityValue(rangeDataPoints.get(i + 1)) <= halfIntensity)) {

        // First point with intensity just bigger than half of total
        // intensity
        double rightY1 = spectrum.getIntensityValue(rangeDataPoints.get(i));
        double rightX1 = spectrum.getMzValue(rangeDataPoints.get(i));

        // Second point with intensity just less than half of total
        // intensity
        double rightY2 = spectrum.getIntensityValue(rangeDataPoints.get(i + 1));
        double rightX2 = spectrum.getMzValue(rangeDataPoints.get(i + 1));

        // We calculate the slope with formula m = Y1 - Y2 / X1 - X2
        double mRight = (rightY1 - rightY2) / (rightX1 - rightX2);

        if (mRight == 0.0) {
          // If slope is zero, we calculate the desired point as the
          // middle point
          xRight = (rightX1 + rightX2) / 2;
        } else {
          // We calculate the desired point (at half intensity) with
          // the
          // linear equation
          // X = X1 + [(Y - Y1) / m ], where Y = half of total
          // intensity
          xRight = rightX1 + (((halfIntensity) - rightY1) / mRight);
        }
        break;
      }
    }

    // We verify the values to confirm we find the desired points. If not we
    // return the same mass value.
    if ((xRight == -1) || (xLeft == -1)) {
      return spectrum.getMzValue(topIndex);
    }

    // The center of left and right points is the exact mass of our peak.
    double exactMass = (xLeft + xRight) / 2;

    return exactMass;
  }
  record Range<T extends Comparable<T>>(T lower, T upper) {
    static Range<Double> closed(double low, double high) {return new Range<>(low, high);}
    boolean contains(T value) {return lower.compareTo(value)<=0 && upper.compareTo(value)>=0;}
  }
  static final class MathUtils {
    // MZmine uses the midpoint of the two order statistics for a fractional rank.
    static double calcQuantile(double[] y, double q) {
      if(q == 0) return 0; // For non-negative y, nothing is below the minimum.
      double[] vals = y.clone();
      Arrays.sort(vals);
      double at = q * (vals.length - 1);
      return (vals[(int)Math.floor(at)] + vals[(int)Math.ceil(at)]) / 2;
    }
  }

  // MinimumSearchFeatureResolver, chromatographic dimension only.
  final double chromThreshold, searchXWidth, minRatio, minAbsoluteHeight;
  final int minDataPoints;
  final double minRelativeHeight = 0;
  final Range<Double> xRange;
  Detectors(double quantile, double width, double ratio, double height, int n, double maxDuration) {
    chromThreshold = quantile;
    searchXWidth = width;
    minRatio = ratio;
    minAbsoluteHeight = height;
    minDataPoints = n;
    xRange = Range.closed(0, maxDuration);
  }
  public List<Range<Double>> resolve(double[] x, double[] y) {
    if (x.length != y.length) {
      throw new AssertionError("Length of x, y and indices array does not match.");
    }

    // Important: empty scans need to be represented by a 0!
    final int valueCount = x.length;

    List<Range<Double>> resolved = new ArrayList<>();

    final int lastScan = valueCount - 1;
    assert valueCount > 0;

    // First, remove all data points below chromatographic threshold.
    final double chromatographicThresholdLevel = MathUtils.calcQuantile(y, chromThreshold);
    double maxY = 0;
    // With non-negative observations, a zero quantile and absolute height
    // require neither a preliminary pass nor a writable copy of the trace.
    if (chromThreshold != 0 || minRelativeHeight != 0) {
      for (int i = 0; i < y.length; i++) {
        if (y[i] < chromatographicThresholdLevel) {
          y[i] = 0.0;
        }
        if (y[i] > maxY) {
          maxY = y[i];
        }
      }
    }

    final double minHeight = Math.max(minAbsoluteHeight, minRelativeHeight * maxY);

    // Current region is a region between two minima, representing a
    // candidate for a resolved peak.
    startSearch:
    for (int currentRegionStart = 0; currentRegionStart < lastScan - 2; currentRegionStart++) {

      // Find at least two consecutive non-zero data points
      if (y[currentRegionStart] == 0.0 || y[currentRegionStart + 1] == 0.0) {
        continue;
      }

      double currentRegionHeight = y[currentRegionStart];

      endSearch:
      for (int currentRegionEnd = currentRegionStart + 1; currentRegionEnd < valueCount;
          currentRegionEnd++) {

        // Update height of current region.
        currentRegionHeight = Math.max(currentRegionHeight, y[currentRegionEnd]);

        // If we reached the end, or if the next intensity is 0, we
        // have to stop here.
        if (currentRegionEnd == lastScan || y[currentRegionEnd + 1] == 0.0) {

          // Find the intensity at the sides (lowest data points).
          final double peakMinLeft = y[currentRegionStart];
          final double peakMinRight = y[currentRegionEnd];

          currentRegionStart = tryToFinalizePeak(x, y, currentRegionEnd, currentRegionStart,
              currentRegionHeight, minHeight, peakMinLeft, peakMinRight, resolved);
          continue startSearch;
        }

        // Minimum duration of peak must be at least searchXRange.
        if (x[currentRegionEnd] - x[currentRegionStart] >= searchXWidth) {

          // Set the RT range to check
          final Range<Double> checkRange = Range.closed(x[currentRegionEnd] - searchXWidth,
              x[currentRegionEnd] + searchXWidth);

          // Search if there is lower data point on the left from
          // current peak i.
          for (int i = currentRegionEnd - 1; i > 0; i--) {

            if (!checkRange.contains(x[i])) {
              break;
            }

            if (y[i] < y[currentRegionEnd]) {

              continue endSearch;
            }
          }

          // Search on the right from current peak i.
          for (int i = currentRegionEnd + 1; i < valueCount; i++) {

            if (!checkRange.contains(x[i])) {
              break;
            }

            if (y[i] < y[currentRegionEnd]) {

              continue endSearch;
            }
          }

          // Find the intensity at the sides (lowest data points).
          final double peakMinLeft = y[currentRegionStart];
          final double peakMinRight = y[currentRegionEnd];

          // If we have reached a minimum which is non-zero, but
          // the peak shape would not fulfill the
          // ratio condition, continue searching for next minimum.
          if (currentRegionHeight >= peakMinRight * minRatio) {
            currentRegionStart = tryToFinalizePeak(x, y, currentRegionEnd, currentRegionStart,
                currentRegionHeight, minHeight, peakMinLeft, peakMinRight, resolved);
            continue startSearch;
          }
        }
      }
    }
    return resolved;
  }

  private int tryToFinalizePeak(double[] x, double[] y, int currentRegionEnd,
      int currentRegionStart, double currentRegionHeight, double minHeight, double peakMinLeft,
      double peakMinRight, List<Range<Double>> resolved) {
    // inclusive start and end values
    final int numberOfDataPoints = currentRegionEnd - currentRegionStart + 1;
    // Check the shape of the peak.
    if (checkPeakShape(x, numberOfDataPoints, currentRegionHeight, minHeight, peakMinLeft,
        peakMinRight, currentRegionEnd, currentRegionStart)) {

      final Range<Double> range = adjustStartAndEnd(x, y, currentRegionStart, currentRegionEnd);

      resolved.add(range);
    }

    // Set the next region start to current region end-1
    // because it will be immediately
    // increased +1 as we continue the for-cycle.
    currentRegionStart = currentRegionEnd - 1;
    return currentRegionStart;
  }

  private boolean checkPeakShape(double[] x, int numberOfDataPoints, double currentRegionHeight,
      double minHeight, double peakMinLeft, double peakMinRight, int currentRegionEnd,
      int currentRegionStart) {
    return numberOfDataPoints >= minDataPoints && currentRegionHeight >= minHeight
        && currentRegionHeight >= peakMinLeft * minRatio
        && currentRegionHeight >= peakMinRight * minRatio && xRange.contains(
        x[currentRegionEnd] - x[currentRegionStart]);
  }

  private static Range<Double> adjustStartAndEnd(double[] x, double[] y,
      int currentRegionStart, int currentRegionEnd) {
    // adjust start and end points of signals to produce better peak shapes
    // (e.g. include 0 intensity points on the edges.), as start and end points of this
    // resolver will never be 0.
    int start = currentRegionStart;
    if (y[currentRegionStart] != 0 && y[Math.max(currentRegionStart - 1, 0)] == 0.0) {
      start = currentRegionStart - 1;
    }

    int end = currentRegionEnd;
    if (y[currentRegionEnd] != 0 && y[Math.min(currentRegionEnd + 1, y.length - 1)] == 0.0) {
      end = currentRegionEnd + 1;
    }
    final Range<Double> range = Range.closed(x[start], x[end]);
    return range;
  }

}
