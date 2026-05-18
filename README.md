# bms2bricks

`bms2bricks` converts simple CICS BMS map source into the BRICKS map DSL used by
the moshix BRICKS CICS emulator.

The converter understands BMS source embedded in JCL members, including common
`DFHMDI` and `DFHMDF` operands and continuation lines.

## Usage

Run directly:

```bash
./bms2bricks.py FUELMAP FUELMAP.map
```

Or print the converted map to stdout:

```bash
./bms2bricks.py FUELMAP
```

After installing the package:

```bash
bms2bricks FUELMAP FUELMAP.map
```

Override the output map name:

```bash
bms2bricks --map FUELMAP FUELMAP FUELMAP.map
```

## Conversion Notes

- BMS `POS=(row,col)` coordinates are converted from 1-based to BRICKS 0-based
  coordinates.
- `UNPROT` named fields become BRICKS `INPUT` fields.
- Named protected fields without `INITIAL` become `INPUT ... PROT`, so BRICKS
  programs can still populate them with `SEND MAP FROM(...)`.
- `IC` becomes `CURSOR AT`.
- `HILIGHT=UNDERLINE` becomes `UNDERSCORE`.
- `ATTRB=NUM` becomes `NUMERIC`.
- Empty anonymous `ASKIP` fields become BRICKS `STOP` statements.
- `COLOR=NEUTRAL` is mapped to `COLOR=WHITE`.

This is intentionally a pragmatic converter for straightforward BMS maps, not a
complete BMS assembler.

## Example

This repository includes:

- `FUELMAP`: source BMS/JCL member
- `FUELMAP.map`: converted BRICKS map
- `custl.map`: sample BRICKS map used as a format reference

## Requirements

Python 3.10 or newer.
