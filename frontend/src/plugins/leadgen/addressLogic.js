export function addressTip(c) {
  return [
    c?.address_kind === "Trading address" && c.address_source ? `Trading address, from ${c.address_source}` : c?.address_kind,
    c?.address_why,
    c?.registered_address ? `Registered office: ${c.registered_address}` : "",
    c?.region_derived ? "Town worked out from the postcode" : "",
  ].filter(Boolean).join(" · ");
}

// The address lines of a company: where it trades, then its registered office when that is somewhere else.
export function addressRows(c) {
  if (!c?.address) return [];
  return [
    [c.address_kind || "Address", c.address],
    ...(c.address_note ? [["Please note", `${c.address_note}. ${c.address_why}.`]] : []),
    ...(c.registered_address ? [["Registered office", c.registered_address]] : []),
  ];
}
