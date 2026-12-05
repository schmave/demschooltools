import { CardContent as MuiCardContent } from "@mui/material";
import React from "react";

const baseSx = {
  "&:last-child": {
    paddingBottom: undefined,
  },
};

const CardContent = React.forwardRef(({ sx, ...props }, ref) => {
  return <MuiCardContent ref={ref} sx={{ ...baseSx, ...sx }} {...props} />;
});

CardContent.displayName = "CardContent";

export default CardContent;
