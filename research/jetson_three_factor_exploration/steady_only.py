"""Steady-state screening without the event replay or experiment runner."""

from itertools import product

from physics import OUT, REG, RPA, Plant, catalog
from screen import static
from cross_validation import model_data, phase_book, save


def main():
    settings,_=catalog()
    rows=[]
    for pair,mode in product(REG["profiles"],REG["modes"]):
        _,capacity,platforms=model_data(pair,"uniform",mode,RPA)
        book=phase_book(pair,mode)
        rates={tuple(p[:2]) for flow in REG["flows"] for p in book[flow]}
        grids={rate:capacity.grid(*rate) for rate in rates}
        for model,ambient in product(settings.values(),REG["ambient_C"]):
            plant=Plant(platforms["frozen"],model,mode,ambient)
            meta=dict(model=model.name,r=model.r_target,half_s=model.half_target,feedback=model.beta,
                      pair=pair,mode=mode,ambient_C=ambient)
            rows.extend(static(plant,grid,a,b,meta) for (a,b),grid in sorted(grids.items()))
    save(OUT/"steady_enumeration.csv.gz",rows)
    print("Steady state",len(rows),flush=True)


if __name__=="__main__":
    main()
