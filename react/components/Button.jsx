import { Button as MuiButton } from "@mui/material";
import React from "react";

const Button = (props) => {
  const { variant = "outlined", ...restOfProps } = props;
  return <MuiButton variant={variant} {...restOfProps} />;
};

export default Button;
