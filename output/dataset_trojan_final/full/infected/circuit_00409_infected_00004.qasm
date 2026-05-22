OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[3];
cswap q[0],q[2],q[1];
mcphase(pi/4) q[2],q[0];
