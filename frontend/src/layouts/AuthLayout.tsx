import type { ReactNode } from "react";
import { brand } from "../config/brand";

export default function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="card w-full max-w-sm p-7 shadow-pop">
        <div className="mb-6 flex flex-col items-center text-center">
          <img src={brand.logo} className="mb-3 h-14 w-14 rounded-2xl" alt="" />
          <h1 className="text-xl font-semibold text-fg">{title}</h1>
          <p className="text-sm text-zinc-500">{brand.name}</p>
        </div>
        {children}
      </div>
    </div>
  );
}
