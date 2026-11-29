"use client";

import * as React from "react";
import {
  Dropdown,
  DropdownContent,
  DropdownItem,
  DropdownTrigger,
  DropdownValue,
} from "@/components/ui/r-dropdown";

export default function DropdownDemo() {
  return (
    <div className="flex min-h-[220px] w-full items-center justify-center p-10 bg-slate-950 text-slate-100">
      <div className="w-64">
        <Dropdown defaultValue="next">
          <DropdownTrigger>
            <DropdownValue placeholder="Pilih Brand / Komponen" />
          </DropdownTrigger>
          <DropdownContent className="w-full">
            <DropdownItem value="asus">ASUS ROG / TUF</DropdownItem>
            <DropdownItem value="lenovo">Lenovo Legion / LOQ</DropdownItem>
            <DropdownItem value="acer">Acer Predator / Nitro</DropdownItem>
            <DropdownItem value="msi">MSI Gaming</DropdownItem>
            <DropdownItem value="hp">HP Omen / Victus</DropdownItem>
          </DropdownContent>
        </Dropdown>
      </div>
    </div>
  );
}
