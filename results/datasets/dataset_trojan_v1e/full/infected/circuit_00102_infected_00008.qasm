OPENQASM 2.0;
include "qelib1.inc";
qreg q[4];
u(0,0,-pi/2) q[0];
cx q[2],q[0];
u(0,0,pi/2) q[0];
