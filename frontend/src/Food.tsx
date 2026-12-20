/** Small original counter-menu illustrations. */
export function Food({ name }: { name: string }) {
  const drink = ["Tea", "Black Tea", "Coffee", "Ginger Tea", "Milk"].includes(
    name,
  );
  const fill: Record<string, string> = {
    "Black Tea": "#92431d",
    Coffee: "#693827",
    Tea: "#c37536",
    Milk: "#fff9e7",
    "Ginger Tea": "#d18c45",
  };
  return (
    <svg aria-hidden="true" viewBox="0 0 120 88" className="food">
      <ellipse cx="60" cy="76" rx="43" ry="6" fill="#593015" opacity=".11" />
      {drink ? (
        <g strokeWidth="2">
          <path
            d="M48 16q-8-6 0-13M61 17q7-6 0-13M73 16q-7-5 0-11"
            stroke="#b6a38b"
            fill="none"
            strokeLinecap="round"
          />
          <ellipse
            cx="60"
            cy="70"
            rx="39"
            ry="8"
            fill="#dfdbc9"
            stroke="#c9bea4"
          />
          <ellipse cx="60" cy="68" rx="34" ry="6" fill="#fffdf5" />
          {name === "Coffee" && (
            <ellipse
              cx="88"
              cy="42"
              rx="14"
              ry="11"
              stroke="#c2ab82"
              fill="none"
              strokeWidth="6"
            />
          )}
          <path
            d="M29 28L38 64Q60 78 82 64L91 28Z"
            fill="#fae5bd"
            stroke="#b99767"
          />
          <path d="M33 32L41 62Q60 73 79 62L87 32Z" fill={fill[name]} />
          <ellipse
            cx="60"
            cy="28"
            rx="31"
            ry="9"
            fill="#fff1cf"
            stroke="#ba9367"
          />
          <ellipse cx="60" cy="29" rx="27" ry="6" fill={fill[name]} />
          <path
            d="M41 38L46 59M51 41L54 63"
            stroke="#fff"
            opacity=".42"
            strokeWidth="4"
          />
          {name === "Coffee" && (
            <path d="M47 29Q49 23 60 28Q75 24 72 29L60 34Z" fill="#fff0c6" />
          )}
          {name === "Ginger Tea" && (
            <path
              d="M80 66l12-8 7 5 9-1 2 7-15 4-8-3Z"
              fill="#edba69"
              stroke="#ab7732"
            />
          )}
        </g>
      ) : (
        <g stroke="#b66324" strokeWidth="2">
          <ellipse
            cx="60"
            cy="66"
            rx="46"
            ry="11"
            fill="#e6ead9"
            stroke="#bdc7b4"
          />
          {name === "Vadai" ? (
            [0, 1].map((i) => (
              <g key={i} transform={"translate(" + i * 20 + " " + i * 15 + ")"}>
                <path
                  fillRule="evenodd"
                  fill="#e59637"
                  d="M18 41Q18 22 48 20Q80 20 80 41Q81 62 49 63Q17 62 18 41M40 41a9 6 0 1 0 18 0a9 6 0 1 0 -18 0"
                />
                <path
                  d="M26 37l6-4m23-5 5 1m1 23 6-4m-34 2 5 3"
                  stroke="#7a6126"
                  strokeWidth="3"
                />
              </g>
            ))
          ) : name === "Samosa" ? (
            <>
              <path fill="#f5ba4f" d="M19 60Q29 24 50 14L85 58Q53 73 19 60" />
              <path fill="#d98a34" d="M50 14L58 62L85 58Z" />
              <path fill="#ffcb62" d="M52 65L80 29L104 62Q79 75 52 65Z" />
            </>
          ) : name === "Bajji" ? (
            [0, 1, 2].map((i) => (
              <rect
                key={i}
                x={17 + i * 22}
                y="15"
                width="23"
                height="56"
                rx="12"
                fill={i === 1 ? "#f6bb47" : "#d77d22"}
                transform="rotate(32 60 46)"
              />
            ))
          ) : name === "Biscuits" ? (
            [0, 1, 2].map((i) => (
              <g
                key={i}
                transform={"translate(" + i * 18 + " " + (18 - i * 6) + ")"}
              >
                <circle cx="41" cy="32" r="23" fill="#efbe75" />
                <path d="M30 25h5m10 13h4m-6-16h5M27 36h6" strokeWidth="4" />
              </g>
            ))
          ) : (
            <>
              <rect
                x="22"
                y="43"
                width="76"
                height="25"
                rx="12"
                fill="#efaa50"
              />
              <path d="M23 50H96" stroke="#b33f2d" strokeWidth="8" />
              <path d="M21 43Q23 13 61 13Q95 13 99 43Z" fill="#f1ad54" />
              <path
                d="M39 32l7-4m10 0 5-4m9 9 6-4"
                stroke="#fff0b3"
                strokeWidth="4"
              />
            </>
          )}
        </g>
      )}
    </svg>
  );
}
