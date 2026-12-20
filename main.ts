// Fastest Bulk IBAN Checksum Validator (Node 22, plain JavaScript in main.ts).
//
// Contract: `node main.ts <id>` reads $MAKEFUN_INPUT_DIR/<id>.in
// (default /input) and writes $MAKEFUN_OUTPUT_DIR/<id>.out (default
// /output). With no argument it reads stdin and writes stdout, which is
// handy for trying the public sample by hand.
//
// Per input line: remove spaces (U+0020 only) and uppercase the rest. If
// the first two characters are not both ASCII A-Z the answer is
// "XX INVALID". Otherwise CC is those two letters and the answer is
// "CC VALID" iff the cleaned length is 15..34, it matches
// /^[A-Z]{2}\d{2}[A-Z0-9]+$/, and moving the first 4 characters to the
// end with A-Z -> 10..35 gives an integer congruent to 1 mod 97; else
// "CC INVALID". Every line gets an answer, empty lines included.
//
// How it is fast:
// - The whole input is read once into a Buffer and scanned byte by byte;
//   no regex, no per-line strings, no BigInt.
// - The mod-97 step for a body character is one table lookup:
//   NEXT[(mod << 8) | byte] is the remainder after appending that byte's
//   digit(s), lowercase folded to uppercase. Every byte that is not
//   [A-Za-z0-9] maps to the sentinel 97 ("already invalid"), and row 97
//   maps everything to 97, so the hot loop needs no validity branch.
//   Non-ASCII bytes land in the sentinel too: the rules guarantee a
//   non-ASCII letter uppercases to a non-ASCII letter, so it can never
//   be a leading ASCII letter or match the pattern, and counting its
//   UTF-8 bytes only inflates the length of a line that is already
//   invalid, which changes no answer.
// - The first 4 characters are held aside. The rearranged number is
//   body * 10^6 + head (two letters are two digits each, plus the two
//   check digits), and 10^6 mod 97 = 27, so the final check is one
//   multiply-add-mod instead of folding four more characters.
// - Lines whose head already decides the answer (fewer than 2 leading
//   letters, or a non-digit in the check digits), lines that grow past
//   34 cleaned characters, and lines with an invalid body character are
//   finished by skipping to the next LF with Buffer.indexOf (native
//   memchr) instead of scanning the rest in JavaScript.
// - Answers are written as bytes into a preallocated, growable Buffer.

import { mkdirSync, readFileSync, writeFileSync } from "node:fs";

const NEXT = new Uint8Array(98 << 8).fill(97);
for (let mod = 0; mod < 97; mod++) {
  const base = mod << 8;
  for (let d = 0; d <= 9; d++) {
    NEXT[base + 48 + d] = (mod * 10 + d) % 97; // 0-9
  }
  for (let l = 0; l < 26; l++) {
    const v = (mod * 100 + l + 10) % 97; // A-Z -> 10..35
    NEXT[base + 65 + l] = v;
    NEXT[base + 97 + l] = v; // a-z, uppercased
  }
}

function processBuffer(input) {
  let buf = input;
  // The spec ends the last line with LF; if a local input does not,
  // append one (cold path) so the pending line is emitted by the same
  // code and a trailing LF never starts an extra line. Empty input
  // stays empty and produces empty output.
  if (buf.length > 0 && buf[buf.length - 1] !== 10) {
    buf = Buffer.concat([buf, Buffer.from([10])]);
  }
  const n = buf.length;
  let out = Buffer.allocUnsafe((n >> 1) + 16);
  let o = 0;
  let i = 0;

  while (i < n) {
    // Head: the first 4 cleaned characters, uppercased. Only a-z folds
    // to A-Z; every other byte keeps its value, so '[' and '{' stay
    // non-letters and the range checks below stay exact.
    let c0 = 0;
    let c1 = 0;
    let c2 = 0;
    let c3 = 0;
    let len = 0;
    let headDone = false;
    while (len < 4) {
      const code = buf[i++];
      if (code === 32) continue; // space: removed
      if (code === 10) {
        headDone = true; // line ended inside the head
        break;
      }
      const up = code >= 97 && code <= 122 ? code - 32 : code;
      if (len === 0) c0 = up;
      else if (len === 1) c1 = up;
      else if (len === 2) c2 = up;
      else c3 = up;
      len++;
    }

    const ccOk = c0 >= 65 && c0 <= 90 && c1 >= 65 && c1 <= 90;
    let valid = false;

    if (!headDone) {
      if (!ccOk || c2 < 48 || c2 > 57 || c3 < 48 || c3 > 57) {
        // The head already decides it: XX INVALID, or CC INVALID when a
        // check digit is not a digit. Skip the rest of the line.
        i = buf.indexOf(10, i) + 1;
      } else {
        // Body: characters from position 4 on, folded into mod 97.
        let mod = 0;
        len = 4;
        for (;;) {
          const code = buf[i++];
          if (code === 10) break;
          if (code === 32) continue;
          mod = NEXT[(mod << 8) | code];
          len++;
          if (len > 34 || mod === 97) {
            // Too long, or an invalid body character: CC INVALID
            // whatever follows, so skip the rest of the line.
            i = buf.indexOf(10, i) + 1;
            break;
          }
        }
        if (len >= 15 && len <= 34 && mod < 97) {
          const head =
            (c0 - 55) * 10000 + (c1 - 55) * 100 + (c2 - 48) * 10 + (c3 - 48);
          valid = (mod * 27 + head) % 97 === 1;
        }
      }
    }

    // Emit one answer line: "CC VALID\n", "CC INVALID\n" or
    // "XX INVALID\n" (11 bytes at most).
    if (o + 11 > out.length) {
      const bigger = Buffer.allocUnsafe(out.length * 2 + 16);
      out.copy(bigger, 0, 0, o);
      out = bigger;
    }
    out[o++] = ccOk ? c0 : 88; // X
    out[o++] = ccOk ? c1 : 88;
    out[o++] = 32;
    if (valid) {
      out[o++] = 86; // V
      out[o++] = 65; // A
      out[o++] = 76; // L
      out[o++] = 73; // I
      out[o++] = 68; // D
    } else {
      out[o++] = 73; // I
      out[o++] = 78; // N
      out[o++] = 86; // V
      out[o++] = 65; // A
      out[o++] = 76; // L
      out[o++] = 73; // I
      out[o++] = 68; // D
    }
    out[o++] = 10;
  }

  return out.subarray(0, o);
}

const inputDir =
  process.env.MAKEFUN_INPUT_DIR || process.env.INPUT_DIR || "/input";
const outputDir =
  process.env.MAKEFUN_OUTPUT_DIR || process.env.OUTPUT_DIR || "/output";
const id = process.argv[2];

if (id !== undefined) {
  const result = processBuffer(readFileSync(inputDir + "/" + id + ".in"));
  const outPath = outputDir + "/" + id + ".out";
  try {
    writeFileSync(outPath, result);
  } catch (err) {
    if (err.code !== "ENOENT") throw err;
    // Output directory does not exist yet: create it and retry once.
    mkdirSync(outputDir, { recursive: true });
    writeFileSync(outPath, result);
  }
} else {
  process.stdout.write(processBuffer(readFileSync(0)));
}
