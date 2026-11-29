"use client";

import { LookCanvas } from "../components/look-canvas";

export default function Home() {
  return <main className="app-shell">
    <header className="topbar"><a className="brand" href="#top" aria-label="Momo Style Studio">momo<span>style</span></a><nav><a className="nav-active" href="#studio">Style studio</a><a href="#saved">Đã lưu</a></nav><button className="profile" aria-label="Mở tài khoản"><span>NK</span></button></header>
    <div className="studio-layout" id="studio"><LookCanvas /></div>
  </main>;
}
