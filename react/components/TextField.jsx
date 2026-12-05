import { TextField as MuiTextField } from "@mui/material";
import React from "react";

const TextField = (props) => {
  const { variant = "outlined", ...restOfProps } = props;
  return <MuiTextField variant={variant} {...restOfProps} />;
};

export default TextField;
