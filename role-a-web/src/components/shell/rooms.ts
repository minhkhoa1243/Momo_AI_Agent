/** Route groups for the shared navbar and independent scroll regions. */
export type Room = "chat" | "studio" | "saved" | "login" | "search";

export function roomFor(pathname: string | null | undefined): Room {
  const p = pathname ?? "/";
  if (p.startsWith("/studio")) return "studio";
  if (p.startsWith("/saved")) return "saved";
  if (p.startsWith("/login") || p.startsWith("/auth") || p.startsWith("/profile")) return "login";
  if (p.startsWith("/search")) return "search";
  return "chat";
}

/** Tab chính trên thanh cố định (thứ tự = thứ tự hiển thị). */
export const TABS = [
  { id: "chat", href: "/" },
  { id: "studio", href: "/studio" },
  { id: "saved", href: "/saved" },
] as const satisfies readonly { id: Room; href: string }[];

/** Set the scroll region before the first paint. */
export const ROOM_BOOT_SCRIPT = `(function(){try{var p=location.pathname,r="chat";if(p.indexOf("/studio")===0)r="studio";else if(p.indexOf("/saved")===0)r="saved";else if(p.indexOf("/login")===0||p.indexOf("/auth")===0||p.indexOf("/profile")===0)r="login";else if(p.indexOf("/search")===0)r="search";document.documentElement.setAttribute("data-room",r)}catch(e){}})()`;
