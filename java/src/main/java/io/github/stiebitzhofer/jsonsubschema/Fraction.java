package io.github.stiebitzhofer.jsonsubschema;

import java.math.BigDecimal;
import java.math.BigInteger;

import com.fasterxml.jackson.databind.JsonNode;

/** An exact number. The denominator is positive, and there is no common divisor. */
record Fraction(BigInteger numerator, BigInteger denominator) implements Comparable<Fraction> {
  static final Fraction ONE = new Fraction(BigInteger.ONE, BigInteger.ONE);
  /** Numbers with more digits would need too much time and memory. */
  private static final int MAX_DIGITS = 5000;

  static Fraction of(BigInteger numerator, BigInteger denominator) {
    BigInteger divisor = numerator.gcd(denominator);
    if (denominator.signum() < 0) divisor = divisor.negate();
    return new Fraction(numerator.divide(divisor), denominator.divide(divisor));
  }

  /** The number that is written in the JSON text, not the nearest double. */
  static Fraction from(JsonNode value) {
    if ((value.isDouble() || value.isFloat()) && !Double.isFinite(value.doubleValue())) {
      throw UnsupportedSchemaException.number(value.asText());
    }
    // A float would be widened to a double with more digits.
    BigDecimal decimal = value.isFloat() ? new BigDecimal(value.asText()) : value.decimalValue();
    if (decimal.signum() == 0) return new Fraction(BigInteger.ZERO, BigInteger.ONE);
    if (Math.abs((long) decimal.scale()) + decimal.precision() > MAX_DIGITS) {
      throw UnsupportedSchemaException.number(decimal.toString());
    }
    return decimal.scale() <= 0 ? new Fraction(decimal.toBigIntegerExact(), BigInteger.ONE)
        : of(decimal.unscaledValue(), BigInteger.TEN.pow(decimal.scale()));
  }

  /** Least common multiple; null if there is no factor. */
  static Fraction lcm(Fraction x, Fraction y) {
    if (x == null || y == null) return x == null ? y : x;
    return of(
        x.numerator.multiply(y.numerator).divide(x.numerator.gcd(y.numerator)),
        x.denominator.gcd(y.denominator));
  }

  boolean isInteger() {
    return denominator.equals(BigInteger.ONE);
  }

  @Override
  public int compareTo(Fraction other) {
    return numerator.multiply(other.denominator).compareTo(other.numerator.multiply(denominator));
  }

  Fraction add(Fraction other) {
    return of(
        numerator.multiply(other.denominator).add(other.numerator.multiply(denominator)),
        denominator.multiply(other.denominator));
  }

  Fraction subtract(Fraction other) {
    return add(other.negate());
  }

  Fraction negate() {
    return new Fraction(numerator.negate(), denominator);
  }

  Fraction times(BigInteger factor) {
    return of(numerator.multiply(factor), denominator);
  }

  /** The greatest integer that is not above this / other. */
  BigInteger floorDiv(Fraction other) {
    BigInteger divisor = denominator.multiply(other.numerator);
    BigInteger[] result = numerator.multiply(other.denominator).divideAndRemainder(divisor);
    boolean isRounded = result[1].signum() != 0 && result[1].signum() != divisor.signum();
    return isRounded ? result[0].subtract(BigInteger.ONE) : result[0];
  }

  boolean isMultipleOf(Fraction other) {
    return numerator.multiply(other.denominator).remainder(denominator.multiply(other.numerator)).signum() == 0;
  }
}
